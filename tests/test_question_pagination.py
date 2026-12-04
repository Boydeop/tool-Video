import json
from pathlib import Path
import tempfile
import threading
import unittest
import urllib.request

from studio.quiz import Quiz
from studio.service import Service
from studio.webapp import create_server


class QuestionPaginationTests(unittest.TestCase):
    def test_old_approved_question_is_reachable_after_501_rendered_rows(self):
        with tempfile.TemporaryDirectory() as folder:
            service = Service(folder)
            q = Quiz(topic='Test', question='Nước', correct='물', wrong1='차',
                     wrong2='우유', wrong3='맥주')
            old = service.store.insert_question(q, batch_id='old-batch')
            with service.store.db(immediate=True) as c:
                c.execute("UPDATE questions SET status='approved',created_at='2000' WHERE id=?", (old,))
                for n in range(501):
                    c.execute("""INSERT INTO questions(id,topic,question,correct,payload,
                        question_hash,answer_hash,status,provider,created_at,batch_id)
                        VALUES(?,?,?,?,?,?,?,'rendered','manual','2026','new-batch')""",
                        (str(n),q.topic,str(n),str(n),json.dumps(q.to_dict()),'q'+str(n),'a'+str(n)))
            server = create_server(service, port=0)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base = 'http://%s:%s' % server.server_address

            def get(query):
                with urllib.request.urlopen(base + '/api/questions?' + query, timeout=5) as response:
                    return json.load(response)

            try:
                ready = get('stage=ready')
                self.assertEqual([item['id'] for item in ready['items']], [old])
                self.assertEqual(ready['counts'], {'ready':1, 'drafts':1, 'trash':0})
                self.assertEqual(get('stage=all')['total'], 1)
                seen = []
                for page in range(1, 27):
                    result = get('stage=rendered&page=' + str(page))
                    self.assertEqual(result['total'], 501)
                    seen.extend(item['id'] for item in result['items'])
                self.assertEqual(len(seen), 501)
                self.assertEqual(len(set(seen)), 501)
                selected = get('stage=rendered&page=2&selected=' + old)
                self.assertEqual(selected['selected'][0]['id'], old)
                self.assertEqual(get('stage=ready&batch=new-batch')['total'], 0)
                self.assertEqual(get('stage=ready&batch=old-batch')['total'], 1)
                service.store.trash_questions([old])
                self.assertEqual(get('stage=ready')['total'], 0)
                trash = get('stage=trash')
                self.assertEqual(trash['total'], 1)
                self.assertEqual(trash['counts']['trash'], 1)
                self.assertEqual(get('stage=trash&page=999')['page'], 1)
            finally:
                server.shutdown()
                server.server_close()
                thread.join(5)

    def test_ui_keeps_selected_question_when_navigating_pages(self):
        import shutil
        import subprocess
        if not shutil.which('node'):
            self.skipTest('Node.js required')
        ui = (Path(__file__).resolve().parents[1] / 'studio/ui.html').read_text()
        code = ui[ui.index('let questionRequest=0;'):ui.index('function filteredQuestions(){')]
        harness = r'''
const assert=require('node:assert/strict');
const nodes={questionFilter:{value:'ready'},batchFilter:{value:'all'}};
const $=id=>nodes[id]??={};
const state={questions:[],selection:new Set(),questionPage:1};
const bank=Array.from({length:21},(_,i)=>({id:String(i),status:'approved'}));
let visible=[];
function renderQuestions(){visible=state.questionItems.map(q=>q.id)}
function notice(message){throw Error(message)}
async function api(url){
 const p=new URLSearchParams(url.split('?')[1]);
 const page=Number(p.get('page'));
 return {page,pages:2,total:21,items:bank.slice((page-1)*20,page*20),
   selected:bank.filter(q=>p.getAll('selected').includes(q.id)),
   counts:{drafts:21,ready:21,trash:0}};
}
'''
        assertions = r'''
(async()=>{
 await loadQuestionPage(1);
 assert.equal(visible.length,20);
 state.selection.add('0');
 await loadQuestionPage(2);
 assert.deepEqual(visible,['20']);
 assert.ok(state.selection.has('0'));
 assert.equal(state.questions.find(q=>q.id==='0').status,'approved');
 assert.equal(nodes.statApproved.textContent,21);
 bank[0].status='rendered';
 await loadQuestionPage(2);
 assert.equal(state.questions.find(q=>q.id==='0').status,'rendered');
 await loadQuestionPage(1);
 assert.equal(state.questionPage,1);
})().catch(e=>{console.error(e);process.exitCode=1});
'''
        result = subprocess.run(['node','-e',harness+code+assertions],
                                capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)
