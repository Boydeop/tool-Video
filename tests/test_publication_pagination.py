import json
from pathlib import Path
import tempfile
import threading
import unittest
import urllib.request

from studio.service import Service
from studio.webapp import create_server


class PublicationPaginationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.service = Service(self.tmp.name)
        self.store = self.service.store
        self.video = Path(self.tmp.name) / 'old.mp4'
        self.video.write_bytes(b'mp4')
        self.when = '2099-01-01T00:00:00+00:00'
        self.outbound = self.store.schedule_outbound_batch(
            self.video,['youtube'],'old','caption',self.when,
            targets={'youtube':'original-account'})['youtube']
        self.legacy = self.store.add_job(self.video,'caption',self.when,target_key='original-page')
        with self.store.db(immediate=True) as c:
            for table,seed in [('outbound_posts',self.outbound),('jobs',self.legacy)]:
                c.execute(f"UPDATE {table} SET created_at='2000',updated_at='2000' WHERE id=?",(seed,))
                columns = [row['name'] for row in c.execute(f'PRAGMA table_info({table})')]
                for n in range(110):
                    values = []
                    for column in columns:
                        values.append({'id':"?",'video_path':"video_path||?",'status':"?",
                                       'created_at':"'2026'",'updated_at':"'2026'"}.get(column,column))
                    # Bind placeholders in the schema's column order.
                    bindings = {'id':f'{table}-{n}','video_path':f'.{n}.mp4',
                                'status':('scheduled','publishing','needs_review')[n%3] if n<6 else 'submitted'}
                    args = [bindings[column] for column in columns if column in bindings]
                    c.execute(f"INSERT INTO {table} ({','.join(columns)}) "
                              f"SELECT {','.join(values)} FROM {table} WHERE id=?",[*args,seed])
        self.server = create_server(self.service,port=0)
        self.thread = threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()
        self.base = 'http://%s:%s' % self.server.server_address
        self.addCleanup(self.close_server)

    def close_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(5)

    def request(self,path,payload=None):
        body = json.dumps(payload).encode() if payload is not None else None
        req = urllib.request.Request(self.base+path,data=body,
                                     headers={'Content-Type':'application/json'})
        with urllib.request.urlopen(req,timeout=5) as response:
            return json.load(response)

    def test_all_actionable_rows_are_visible_and_history_pages_are_complete(self):
        for rows,old in [(self.store.list_jobs(1),self.legacy),
                         (self.store.list_outbound(1),self.outbound)]:
            self.assertEqual(len(rows),8)  # Seven actionable plus one history item.
            self.assertIn(old,[row['id'] for row in rows])
        status = self.request('/api/status')
        self.assertIn(self.legacy,[row['id'] for row in status['jobs']])
        self.assertIn(self.outbound,[row['id'] for row in status['outbound_posts']])
        seen = set()
        page = self.request('/api/publications')
        self.assertEqual(len(page['active']),14)
        self.assertEqual(page['history_total'],208)
        expected_active = {(row['legacy'],row['id']) for row in page['active']}
        for number in range(1,page['pages']+1):
            result = self.request(f'/api/publications?page={number}')
            self.assertEqual(expected_active,{(row['legacy'],row['id']) for row in result['active']})
            for row in result['history']:
                key = (row['legacy'],row['id'])
                self.assertNotIn(key,seen)
                self.assertNotIn(key,expected_active)
                seen.add(key)
        self.assertEqual(len(seen),208)
        self.assertEqual(self.request('/api/publications?page=999')['page'],page['pages'])
        with self.store.db(immediate=True) as c:
            c.execute("UPDATE jobs SET status='scheduled'")
            c.execute("UPDATE outbound_posts SET status='scheduled'")
        self.assertEqual(len(self.store.list_jobs(1)),111)
        self.assertEqual(len(self.store.list_outbound(1)),111)
        self.assertEqual(len(self.request('/api/publications')['active']),222)

    def test_oldest_jobs_can_be_cancelled_and_rescheduled(self):
        for jid,legacy in [(self.outbound,False),(self.legacy,True)]:
            self.request('/api/publication/manage',{'id':jid,'legacy':legacy,'action':'cancel'})
            page = self.request('/api/publications')
            self.assertNotIn(jid,[row['id'] for row in page['active']])
            self.assertIn(jid,[row['id'] for row in page['history']])
            self.request('/api/publication/manage',{'id':jid,'legacy':legacy,'action':'retry',
                                                    'when':self.when,'confirmed':True})
            page = self.request('/api/publications?page=999')
            self.assertIn(jid,[row['id'] for row in page['active']])
        # Fresh scheduling preserves the old creation date and still stays visible.
        self.request('/api/publication/manage',{'id':self.outbound,'action':'cancel'})
        new = self.store.schedule_outbound_batch(self.video,['youtube'],'new','caption',self.when,
                                                 targets={'youtube':'confirmed-account'})['youtube']
        self.assertEqual(new,self.outbound)
        self.assertIn(new,[row['id'] for row in self.request('/api/publications')['active']])

    def test_actual_javascript_lists_old_jobs_and_cancels_both_queues(self):
        import shutil
        import subprocess
        if not shutil.which('node'):
            self.skipTest('Node.js required')
        ui = (Path(__file__).resolve().parents[1]/'studio/ui.html').read_text()
        code = ui[ui.index('let publicationRequest=0;'):ui.index('$("ytImport").addEventListener')]
        harness = r'''
const assert=require('node:assert/strict');
function make(tag,text=''){
 return {tag,textContent:text,children:[],disabled:false,
   append(...nodes){this.children.push(...nodes)},
   replaceChildren(){this.children=[]},setAttribute(){},addEventListener(){}};
}
const nodes={};const $=id=>nodes[id]??=make('div');
const state={};let allowConfirm=true;
function confirm(){return allowConfirm}
function notice(message){throw Error(message)}
async function run(fn){return await fn()}
async function api(path,body){
 const response=await fetch(BASE+path,{method:body?'POST':'GET',
   headers:{'Content-Type':'application/json'},body:body?JSON.stringify(body):undefined});
 const data=await response.json();
 if(!response.ok)throw Error(JSON.stringify(data));
 return data;
}
function findRow(id){
 const index=state.publications.findIndex(row=>row.id===id);
 assert.ok(index>=0,'old job must have a visible row');
 return $('crossJobs').children[index];
}
'''
        assertions = r'''
(async()=>{
 await loadPublications();
 assert.equal($('crossJobs').children.length,34);
 for(const id of [OUTBOUND,LEGACY]){
   const row=findRow(id);
   const cancel=row.children[4].children.find(node=>node.tag==='button'&&node.textContent==='Huỷ lịch');
   assert.ok(cancel,'visible cancellation action');
   await cancel.onclick();
   assert.equal(state.publications.find(post=>post.id===id).status,'cancelled');
 }
 await loadPublications(2);
 assert.equal(state.publicationPage,2);
 const active=state.publications.find(post=>post.status==='needs_review');
 allowConfirm=false;
 await changePublication(active,'cancel');
 assert.equal(state.publications.find(post=>post.id===active.id).status,'needs_review');
 allowConfirm=true;
 await changePublication(active,'cancel');
 assert.ok(!state.publications.some(post=>post.id===active.id&&post.status==='needs_review'));
})().catch(error=>{console.error(error);process.exitCode=1});
'''
        constants = f'const BASE={json.dumps(self.base)},OUTBOUND={json.dumps(self.outbound)},LEGACY={json.dumps(self.legacy)};\n'
        result = subprocess.run(['node','-e',constants+harness+code+assertions],
                                capture_output=True,text=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)
