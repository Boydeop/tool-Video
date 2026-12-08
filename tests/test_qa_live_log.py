"""Final dictionary evidence remains observable during work and after restart."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch

from studio.database import Store
from studio.service import Service
from studio.webapp import create_server
from test_krdict_review_thumbnails import FakeDictionary, quiz


class LiveQALogTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.service = Service(folder.name)
        self.store = self.service.store
        self.qid = self.store.insert_question(quiz())

    def verify(self, dictionary=None):
        with patch('studio.review.KRDict', return_value=dictionary or FakeDictionary()):
            return self.service.verify_generated(self.qid)

    def test_saved_final_result_contains_evidence_and_survives_restart(self):
        client = FakeDictionary()
        original = client.lookup
        with patch.object(client, 'lookup', side_effect=lambda word: {
                **original(word), 'cache_hit': word != '물', 'fetched_at': '2026-12-08T01:00:00+00:00'}):
            self.assertEqual(self.verify(client)['status'], 'verified')
        events = self.store.list_qa_events()['events']
        choices = [event for event in events if event['kind'] == 'choice_result']
        self.assertEqual(len(choices), 4)
        self.assertTrue(all(event['passed'] for event in choices))
        self.assertEqual([event['access'] for event in choices], ['api', 'cache', 'cache', 'cache'])
        final = self.store.list_qa_events(final_only=True)['events']
        self.assertEqual(len(final), 1)
        self.assertEqual((final[0]['kind'], final[0]['question_id'], final[0]['passed']), ('qa_saved', self.qid, True))
        self.assertEqual(final[0]['evidence']['물']['headword_codes'], ['123'])
        self.assertEqual(final[0]['evidence']['물']['translations'], ['Nước'])
        self.assertEqual(len(final[0]['content_digest']), 64)
        reopened = Store(self.store.path)
        self.assertEqual(reopened.list_qa_events()['events'], events)

    def test_dictionary_failure_never_logs_final_pass_or_exception_secrets(self):
        client = FakeDictionary()
        with patch.object(client, 'lookup', side_effect=RuntimeError('secret-api-key')):
            self.assertNotEqual(self.verify(client)['status'], 'verified')
        events = self.store.list_qa_events()['events']
        self.assertNotIn('secret-api-key', json.dumps(events))
        self.assertFalse(any(event.get('passed') for event in events))
        self.assertEqual(self.store.list_qa_events(final_only=True)['events'][0]['passed'], False)

    def test_render_gate_is_logged_before_renderer_with_exact_content_manifest(self):
        self.verify()
        def renderer(questions, path, **kwargs):
            latest = self.store.list_qa_events()['events'][-1]
            self.assertEqual(latest['kind'], 'render_gate_passed')
            self.assertTrue(latest['passed'])
            self.assertEqual(latest['manifest'][0]['question_id'], self.qid)
            self.assertEqual(latest['manifest'][0]['final_validator'], 'KRDict')
            self.assertEqual(latest['manifest'][0]['evidence']['물']['translations'], ['Nước'])
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'synthetic-mp4')
            return str(path)
        with patch('studio.service.render', side_effect=renderer), patch('studio.metadata.verify_metadata'), patch('studio.thumbnails.ensure_thumbnail'):
            self.service.render_approved([self.qid], filename='proof.mp4')
        self.assertEqual(self.store.list_qa_events()['events'][-1]['kind'], 'render_completed')

    def test_stale_qa_blocks_render_and_never_logs_gate_pass(self):
        self.store.set_question_qa(self.qid, 'verified', {'version': 5})
        with patch('studio.service.render') as renderer:
            with self.assertRaises(ValueError):
                self.service.render_approved([self.qid])
            renderer.assert_not_called()
        final = self.store.list_qa_events(final_only=True)['events']
        self.assertEqual([(event['kind'], event['passed']) for event in final], [('render_blocked', False)])

    def test_cursor_pagination_has_no_gaps_and_can_reach_old_records(self):
        for index in range(245):
            self.store.append_qa_event({'kind': 'qa_saved', 'run_id': 'one' if index % 2 else 'two', 'passed': False})
        recent = self.store.list_qa_events()
        older = self.store.list_qa_events(before=recent['next_before'])
        self.assertEqual((len(recent['events']), len(older['events'])), (100, 100))
        self.assertLess(older['events'][-1]['id'], recent['events'][0]['id'])
        cursor, seen = 0, []
        while True:
            page = self.store.list_qa_events(after=cursor, limit=80, run_id='one', final_only=True)
            seen.extend(event['id'] for event in page['events'])
            cursor = page['next_after']
            if not page['has_more']:
                break
        self.assertEqual(len(seen), 122)
        self.assertEqual(len(seen), len(set(seen)))
        with self.assertRaises(ValueError):
            self.store.list_qa_events(limit=201)

    def test_http_log_is_live_while_dictionary_request_is_waiting(self):
        waiting, release = threading.Event(), threading.Event()
        client, original = FakeDictionary(), FakeDictionary().lookup
        def lookup(word):
            waiting.set()
            if not release.wait(5):
                raise RuntimeError('Test timed out')
            return original(word)
        server = create_server(self.service, port=0)
        server_thread = threading.Thread(target=server.serve_forever, daemon=True)
        server_thread.start()
        base = 'http://127.0.0.1:' + str(server.server_address[1])
        task = {'id': 'task-one', 'run_id': 'run-one'}
        errors = []
        def worker():
            try:
                with self.service.production_scope(task), patch.object(client, 'lookup', side_effect=lookup):
                    self.verify(client)
            except Exception as error:
                errors.append(error)
        thread = threading.Thread(target=worker, daemon=True)
        thread.start()
        try:
            self.assertTrue(waiting.wait(3))
            with urllib.request.urlopen(base + '/api/qa-log?run_id=run-one', timeout=3) as response:
                data = json.load(response)
            self.assertEqual(data['events'][-1]['kind'], 'choice_started')
            self.assertTrue(all(event['question_id'] == self.qid for event in data['events']))
            with urllib.request.urlopen(base + '/api/qa-log?final_only=1', timeout=3) as response:
                self.assertEqual(json.load(response)['events'], [])
            release.set()
            thread.join(3)
            self.assertFalse(errors)
            with urllib.request.urlopen(base + '/api/qa-log?final_only=1&run_id=run-one', timeout=3) as response:
                self.assertTrue(json.load(response)['events'][-1]['passed'])
            with self.assertRaises(urllib.error.HTTPError) as error:
                urllib.request.urlopen(base + '/api/qa-log?limit=999', timeout=3)
            self.assertEqual(error.exception.code, 400)
        finally:
            release.set()
            thread.join(5)
            server.shutdown()
            server.server_close()
            server_thread.join(5)

    @unittest.skipUnless(shutil.which('node'), 'Node.js required')
    def test_ui_keeps_cursor_after_disconnect_and_renders_final_results_safely(self):
        source = (Path(__file__).resolve().parents[1] / 'studio' / 'ui.js').read_text(encoding='utf-8')
        code = source[source.index('let qaLogAfter='):source.index('async function initialize(){')]
        harness = r'''
const assert=require('node:assert/strict');
function make(tag,text,cls){return {tag,textContent:text||'',className:cls||'',dataset:{},children:[],
 append(...items){for(const item of items){item.parent=this;this.children.push(item)}},
 prepend(item){item.parent=this;this.children.unshift(item)},
 replaceChildren(...items){this.children=[];this.append(...items)},
 get lastElementChild(){return this.children.at(-1)},
 remove(){this.parent.children=this.parent.children.filter(item=>item!==this)},addEventListener(){}}}
const nodes={};const $=id=>nodes[id]??=make('div');
$('qaLogRun').value='';
const state={productionRuns:[]};
let scheduled=[];function setTimeout(callback){scheduled.push(callback);return scheduled.length}
function clearTimeout(){}
let calls=[],answers=[];
async function api(url){calls.push(url);const result=answers.shift();if(result instanceof Error)throw result;return result}
function event(id,passed){return {id,kind:'qa_saved',passed,clue:'<script>not executable</script>',created_at:'2026-12-08T01:00:00Z'}}
'''
        assertions = r'''
(async()=>{
 answers.push({events:[event(1,true),event(2,false)],next_after:2,next_before:1});
 await loadQaLog();
 assert(calls[0].includes('final_only=1'));
 assert.equal(qaLogAfter,2);
 assert($('qaLogRows').children[0].children[0].textContent.includes('CHƯA ĐẠT'));
 assert($('qaLogRows').children[1].children[0].textContent.includes('ĐẠT · câu đã lưu'));
 assert($('qaLogRows').children[1].children[0].textContent.includes('<script>not executable</script>'));
 answers.push(new Error('offline'));await loadQaLog();
 assert.equal(qaLogAfter,2);assert.equal($('qaLogRows').children.length,2);
 assert($('qaLogStatus').textContent.includes('Mất kết nối'));
 answers.push({events:[event(3,true)],next_after:3,next_before:3});await loadQaLog();
 assert(calls.at(-1).includes('after=2'));
 assert.equal(qaLogAfter,3);
 assert.deepEqual($('qaLogRows').children.map(row=>row.dataset.eventId),['3','2','1']);
})().catch(error=>{console.error(error);process.exit(1)});
'''
        result = subprocess.run(['node', '-e', harness + code + assertions], capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == '__main__':
    unittest.main()
