
(function(){
"use strict";
const $=id=>document.getElementById(id);
const state={topic:"",questions:[],batches:[],jobs:[],videos:[],providers:{},models:{},modelLists:{},
 production:{},productionInit:false,facebook:{},selection:new Set(),questionPage:1,
 trash:[],busy:false,activeRender:false,autoToast:null,lastVideo:"",editingQuestion:null,logoX:.82,logoY:.10,
 videoPage:1,productionRuns:[],outbound:[],youtube:{},instagram:{},autoCurrent:"",upcomingEvents:[]};
function make(tag,text,cls){const el=document.createElement(tag);if(text!==undefined)el.textContent=String(text);if(cls)el.className=cls;return el}
function notice(message,type){const el=$("toast");el.textContent=message;el.className="result visible "+(type||"");if(state.autoToast)clearTimeout(state.autoToast);state.autoToast=setTimeout(()=>{el.className="result"},6500)}
async function api(url,body){
 const options={cache:"no-store"};
 if(body!==undefined){options.method="POST";options.headers={"Content-Type":"application/json"};options.body=JSON.stringify(body)}
 const response=await fetch(url,options);
 const content=await response.json().catch(()=>({error:"Server không trả dữ liệu hợp lệ."}));
 if(!response.ok)throw Error(content.error||("HTTP "+response.status));
 return content;
}
function showPanel(name){
 document.querySelectorAll("[data-nav]").forEach(el=>el.classList.toggle("active",el.dataset.nav===name));
 document.querySelectorAll(".panel").forEach(el=>el.classList.toggle("active",el.id==="panel-"+name));
 window.scrollTo({top:0,behavior:"smooth"});
}
document.querySelectorAll("[data-nav]").forEach(el=>el.addEventListener("click",()=>showPanel(el.dataset.nav)));
$("openModels").addEventListener("click",()=>{showPanel("keys");$("modelConfig").scrollIntoView({behavior:"smooth",block:"start"})});
async function run(fn,success){
 if(state.busy)return;
 state.busy=true;
 document.body.classList.add("busy");
 try{const result=await fn();if(success)notice(success,"success");return result}
 catch(err){notice("Lỗi: "+err.message,"error");return null}
 finally{state.busy=false;document.body.classList.remove("busy");updateSelection()}
}
async function chooseTopic(excludeCurrent){
 const suffix=excludeCurrent&&state.topic?"?exclude="+encodeURIComponent(state.topic):"";
 const r=await api("/api/topic/random"+suffix);
 state.topic=r.topic;$("topicName").textContent=r.topic;
}
$("reroll").addEventListener("click",()=>run(()=>chooseTopic(true),"Đã chọn chủ đề khác."));
async function createQuestions(daily){
 const count=Number($("count").value),level=$("level").value;
 const result=await run(async()=>{
   let response;
   if(daily)response=await api("/api/daily",{count:count});
   else response=await api("/api/generate",{topic:state.topic,level:level,count:count});
   await loadStatus();
   if(response.plan&&response.plan.topic){state.topic=response.plan.topic;$("topicName").textContent=state.topic}
   if(response.accepted&&response.accepted.length){
     state.selection=new Set(response.accepted);
     $("questionFilter").value="draft";
     if(response.batch_id)$("batchFilter").value=response.batch_id;
     state.questionPage=1;
     await loadQuestionPage();
     showPanel("questions");$("manualWorkspace").open=true;
     notice("Đã tạo "+response.accepted.length+" câu nháp. Hãy xem và duyệt đáp án trước khi xuất video.","success");
   }else if(response.skipped){notice("Chủ đề của hôm nay đã được tạo. Bạn vẫn có thể dùng nút tạo câu hỏi ngẫu nhiên.")}
   else {notice("Chưa tạo được câu hỏi. Kiểm tra API key / quota tại mục API Key TXT.","error")}
   if(response.errors&&response.errors.length)notice("API thông báo: "+response.errors.join("; "), "error");
   return response;
 });
 return result;
}
$("generate").addEventListener("click",()=>createQuestions(false));
$("daily").addEventListener("click",()=>createQuestions(true));
function selectedApproved(){
 return state.questions.filter(q=>state.selection.has(q.id)&&
           (q.status==="approved"||q.status==="auto_approved")&&hasDictionaryEvidence(q)).map(q=>q.id)
}
function hasDictionaryEvidence(q){
 const r=q.qa_report||{},d=r.dictionary||{};
 return r.version>=6&&r.final_validator==="KRDict"&&r.mode==="strict"&&r.outcome==="verified"&&
   [q.correct,q.wrong1,q.wrong2,q.wrong3].every(word=>d[word]?.exact===true&&
     d[word].translations?.length&&d[word].headword_codes?.some(Boolean)&&
     d[word].match_to_displayed_meaning>=.6)&&d[q.correct].match_to_clue>=.6&&
   [q.wrong1,q.wrong2,q.wrong3].every(word=>d[word].match_to_clue<.7);
}
function selectedForApproval(){
 return state.questions.filter(q=>state.selection.has(q.id)&&
          ["draft","rejected","auto_approved"].includes(q.status)&&hasDictionaryEvidence(q)).map(q=>q.id);
}
function updateSelection(){
 for(const id of ["previewMotion","testVietnamese","testKorean","saveAnswerEditor"]){
   $(id).disabled=state.busy||state.activeRender;
 }
 $("autoStart").disabled=state.busy||state.activeRender;
 $("cacheClear").disabled=state.busy||state.activeRender;
 const ids=state.selection,approved=selectedApproved().length;
 const trash=$("questionFilter").value==="trash";
 $("trashSelected").disabled=state.busy||state.activeRender||trash||ids.size===0;
 $("restoreSelected").disabled=state.busy||state.activeRender||!trash||ids.size===0;
 $("restoreSelected").style.display=trash?"inline-flex":"none";
 $("emptyTrash").disabled=state.busy||state.activeRender||!state.questionCounts?.trash;
 $("emptyTrash").style.display=trash?"inline-flex":"none";
 $("repairSelected").disabled=state.busy||state.activeRender||trash;
 $("cleanupDrafts").disabled=state.busy||state.activeRender;

 const canApprove=selectedForApproval().length>0;
 $("selectedCount").textContent="Đã chọn "+ids.size+" câu · "+approved+" sẵn sàng xuất";
 $("approve").disabled=state.busy||state.activeRender||!canApprove;
 $("makeSelectedVideo").disabled=state.busy||state.activeRender||approved===0||approved>120;
 $("makeSelectedVideo").textContent=approved?"🎬 Làm video từ "+approved+" câu đã chọn":"🎬 Làm video từ câu đã chọn";



}
let questionRequest=0;
async function loadQuestionPage(page=state.questionPage,pageSize=20){
 const request=++questionRequest;
 const stage=$("questionFilter").value,batch=$("batchFilter").value;
 try{
   const query=new URLSearchParams({stage,batch,page:String(page),page_size:String(pageSize)});
   for(const id of state.selection)query.append("selected",id);
   const result=await api("/api/questions?"+query);
   if(request!==questionRequest)return;
   const retained=result.selected||[];
   state.selection=new Set(retained.map(q=>q.id));
   state.questions=[...new Map([...retained,...result.items].map(q=>[q.id,q])).values()];
   state.questionItems=result.items;
   state.questionPage=result.page;
   state.questionPages=result.pages;
   state.questionTotal=result.total;
   state.questionCounts=result.counts;
   $("statQuestions").textContent=result.counts.drafts;
   $("statApproved").textContent=result.counts.ready;
   $("draftSummary").textContent=result.counts.drafts+" bản nháp";
   $("openTrash").textContent="Thùng rác ("+result.counts.trash+")";
   renderQuestions();
   return result;
 }catch(error){
   if(request===questionRequest)notice("Không tải được câu hỏi: "+error.message,"error");
 }
}
function filteredQuestions(){
 return state.questionItems||[];
}
function renderBatches(){
 const sel=$("batchFilter"),previous=sel.value;
 sel.replaceChildren();
 const all=make("option","Tất cả lô nội dung");all.value="all";sel.append(all);
 for(const batch of state.batches){
  const o=make("option",batch.topic+" · "+batch.batch_id.slice(0,8)+" · "+batch.total+" câu");
  o.value=batch.batch_id;sel.append(o);
 }
 sel.value=[...sel.options].some(o=>o.value===previous)?previous:"all";
}
function renderQuestions(){
 const rows=$("questionRows");rows.replaceChildren();
 const display=filteredQuestions();
 const maxPage=state.questionPages||1;
 $("emptyQuestions").style.display=display.length?"none":"block";
 $("emptyQuestions").querySelector("strong").textContent=
   state.questions.length?"Không có câu ở trạng thái/lô này":"Chưa có câu hỏi";
 $("emptyQuestionHint").textContent=state.questions.length?
   "Đổi bộ lọc sang Đã duyệt để xem câu đã đạt QA hoặc đã tự sửa.":
   "Vào mục Tạo câu hỏi để tạo bộ câu hỏi đầu tiên.";
 for(const q of display){
   const tr=make("tr"),selection=make("td"),cb=make("input");
   cb.type="checkbox";cb.value=q.id;
   cb.checked=state.selection.has(q.id);
   cb.disabled=q.status==="rendered";
   cb.addEventListener("change",()=>{
     if(cb.checked)state.selection.add(q.id);else state.selection.delete(q.id);
     updateSelection();
   });
   selection.append(cb);tr.append(selection);
   const status=make("td");
   const labels={draft:q.provider==="manual"?"Chờ duyệt tay":
       q.qa_outcome==="needs_review"?"AI tạo · Cần kiểm chứng":
       q.qa_outcome==="unavailable"?"AI tạo · API kiểm chứng lỗi":
       q.qa_outcome==="stale"?"Đã chỉnh sửa · Cần kiểm chứng":"AI tạo · Chưa kiểm chứng",
       approved:hasDictionaryEvidence(q)?"Đã duyệt · KRDict đã kiểm chứng":"Cần kiểm chứng lại bằng KRDict",auto_approved:q.qa_outcome==="verified"?(hasDictionaryEvidence(q)?"KRDict kiểm chứng · Chưa xuất":"Cần kiểm chứng lại bằng KRDict"):
         "Cần kiểm chứng lại bằng KRDict",
       rendered:"Đã xuất video",rejected:"Đã từ chối"};
   const colorStatus=["approved","auto_approved"].includes(q.status)&&!hasDictionaryEvidence(q)?"draft":q.status;
   status.append(make("span",labels[q.status]||q.status,"status "+colorStatus));
   if(q.qa_report?.dictionary_confirmed!==undefined)
     status.append(make("small","KRDict: "+q.qa_report.dictionary_confirmed+"/4 nguyên mục từ · "+
       (q.qa_outcome==="verified"?"QA đã đạt":"QA chưa đạt")));
   const reason=(q.qa_report?.issues||q.qa_report?.structural_issues||[]).slice(0,2).join("; ");
   if(reason)status.append(make("small","QA: "+reason));
   if(q.qa_report?.tier)status.append(make("small","Bằng chứng: "+
     ({"dictionary_final":"KRDict kiểm chứng cuối cùng",
       "dictionary+blind_ai":"QA cũ · Cần kiểm chứng lại bằng KRDict",
       "dictionary_components+blind_ai":"Thành phần KRDict + AI kiểm tra cụm",
       "blind_ai_only":"AI hỏi ngược","needs_review":"Cần kiểm tra thêm"}[q.qa_report.tier]||q.qa_report.tier)));
   if(q.qa_report?.version>=5){
     const evidence=make("details");evidence.append(make("summary","Xem mục từ KRDict của 4 đáp án"));
     for(const word of [q.correct,q.wrong1,q.wrong2,q.wrong3]){
       const item=q.qa_report.dictionary?.[word]||{};
       evidence.append(make("small",word+": "+(item.exact&&item.headword_codes?.some(Boolean)?
         "mã "+item.headword_codes.filter(Boolean).join(", ")+" · "+(item.translations||[]).slice(0,3).join("; "):
         "chưa có nguyên mục từ được xác nhận")));
     }
     status.append(evidence);
   }
   if(q.qa_report?.repair?.changes){
     const changes=make("details");changes.append(make("summary","Đã tự sửa · xem trước/sau"));
     for(const change of q.qa_report.repair.changes)
       changes.append(make("div",change.field+": "+change.before+" → "+change.after));
     status.append(changes);
   }
   tr.append(status);
   const topic=make("td");
   topic.append(make("strong",q.topic),make("small",q.level+" · Lô "+(q.batch_id||"cũ").slice(0,8)));
   tr.append(topic);
   const clueCell=make("td");
   clueCell.append(make("strong",q.short_clue||q.clue||q.question));
   if(q.question!==(q.short_clue||q.clue||q.question))clueCell.append(make("small","Gốc: "+q.question));
   const answerCell=make("td");
   answerCell.append(make("strong",q.correct));
   answerCell.append(make("small",(q.romanization||"Phiên âm cần duyệt")+
     (q.meaning?" · "+q.meaning:" · Chưa có nghĩa được duyệt")));
   const detailsCell=make("td");
   const parts=["correct","wrong1","wrong2","wrong3"];
   for(const k of parts){
     const roman=k==="correct"?q.romanization:q[k+"_romanization"];
     const meaning=k==="correct"?q.meaning:q[k+"_meaning"];
     detailsCell.append(make("small",k+": "+(roman||"thiếu phiên âm")+" · "+(meaning||"thiếu nghĩa")));
   }
   if(q.status!=="rendered" && $("questionFilter").value!=="trash"){
     const edit=make("button","Sửa 4 đáp án","btn secondary small");
     edit.addEventListener("click",()=>openAnswerEditor(q.id));
     detailsCell.append(edit);
   }
   const history=make("button","Lịch sử tự sửa","btn secondary small");
   history.addEventListener("click",async()=>{
     const result=await run(()=>api("/api/answers/history?id="+encodeURIComponent(q.id)));
     if(!result)return;
     $("repairStatus").textContent=result.history.length?
       result.history.map(row=>new Date(row.created_at).toLocaleString("vi-VN")+": "+
         ["question",...ANSWER_FIELDS].map(key=>row.before[key]!==row.after[key]?
            row.before[key]+" → "+row.after[key]:"").filter(Boolean).join("; ")).join(" | "):
       "Câu này chưa có lần tự sửa đã lưu.";
   });
   detailsCell.append(history);
   tr.append(clueCell,answerCell,detailsCell);
   rows.append(tr);
 }
 $("questionPageInfo").textContent="Trang "+state.questionPage+" / "+maxPage+" · "+(state.questionTotal||0)+" câu";
 $("prevQuestions").disabled=state.questionPage<=1;
 $("nextQuestions").disabled=state.questionPage>=maxPage;
 updateSelection();
}

const ANSWER_FIELDS=["correct","wrong1","wrong2","wrong3"];
function openAnswerEditor(id){
 const q=state.questions.find(item=>item.id===id);
 if(!q || q.status==="rendered")return;
 state.editingQuestion=id;
 $("answerEditor").style.display="block";
 $("answerEditorClue").textContent="Câu: "+(q.short_clue||q.question);
 const target=$("answerEditorRows");target.replaceChildren();
 ANSWER_FIELDS.forEach((key,index)=>{
   const row=make("div");row.style.cssText="background:white;border:1px solid #e1e8f1;border-radius:12px;padding:12px";
   row.append(make("strong",["Đáp án đúng","Phương án sai 1","Phương án sai 2","Phương án sai 3"][index]+": "+q[key]));
   const fields=make("div");fields.className="fieldrow";fields.style.marginTop="10px";
   for(const type of ["romanization","meaning"]){
     const col=make("label");col.className="field";
     const header=make("span",type==="romanization"?"Phiên âm Latin":"Nghĩa tiếng Việt");
     const input=make("input");input.type="text";input.maxLength=120;
     input.id="edit_"+key+"_"+type;
     input.value=q[key==="correct"?(type==="romanization"?"romanization":"meaning"):key+"_"+type]||"";
     col.append(header,input);fields.append(col);
   }
   row.append(fields);target.append(row);
 });
 $("answerEditor").scrollIntoView({behavior:"smooth",block:"start"});
}
$("closeAnswerEditor").addEventListener("click",()=>{$("answerEditor").style.display="none";state.editingQuestion=null});
$("saveAnswerEditor").addEventListener("click",async()=>{
 if(state.activeRender){notice("Chờ hoặc tạm dừng sản xuất trước khi lưu đáp án.","error");return}
 if(!state.editingQuestion)return;
 const details={};
 ANSWER_FIELDS.forEach(key=>{
  for(const type of ["romanization","meaning"]){
   const field=key==="correct"?type:key+"_"+type;
   details[field]=$("edit_"+key+"_"+type).value.trim();
  }
 });
 const updated=await run(()=>api("/api/answers/save",{id:state.editingQuestion,details}));
 if(updated){
   $("answerEditor").style.display="none";
   state.selection.clear();state.editingQuestion=null;
   $("questionFilter").value="draft";
   await loadStatus();notice("Đã lưu 4 đáp án. Hãy duyệt lại nội dung.","success");
 }
});
$("questionFilter").addEventListener("change",()=>{state.questionPage=1;state.selection.clear();loadQuestionPage()});
$("batchFilter").addEventListener("change",()=>{state.questionPage=1;state.selection.clear();loadQuestionPage()});
$("prevQuestions").addEventListener("click",()=>{loadQuestionPage(state.questionPage-1)});
$("nextQuestions").addEventListener("click",()=>{loadQuestionPage(state.questionPage+1)});
function openDrafts(stage="ready"){
 $("manualWorkspace").open=true;$("questionFilter").value=stage;state.selection.clear();
 state.questionPage=1;loadQuestionPage();$("manualWorkspace").scrollIntoView({behavior:"smooth",block:"start"});
}
$("openDraftBank").addEventListener("click",()=>openDrafts());
$("openTrash").addEventListener("click",()=>openDrafts("trash"));
async function manageDrafts(action){
 if(state.activeRender){notice("Tạm dừng sản xuất trước khi dọn bản nháp.","error");return}
 const ids=Array.from(state.selection);
 const prompt={trash:"Chuyển các bản nháp đã chọn vào Thùng rác? Có thể khôi phục.",
  cleanup:"Chuyển tất cả bản nháp AI chưa dùng (kể cả câu đã duyệt) vào Thùng rác? Video không bị xóa; có thể khôi phục bản nháp.",
  purge:"Xóa vĩnh viễn bản nháp trong Thùng rác? Không xóa video."}[action];
 if(prompt&&!confirm(prompt))return;
 const reply=await run(()=>api("/api/questions/manage",{action,ids}));
 if(reply){state.selection.clear();await loadStatus();notice("Đã xử lý bản nháp. Video được giữ nguyên.","success")}
}
$("trashSelected").addEventListener("click",()=>manageDrafts("trash"));
$("cleanupDrafts").addEventListener("click",()=>manageDrafts("cleanup"));
$("restoreSelected").addEventListener("click",()=>manageDrafts("restore"));
$("emptyTrash").addEventListener("click",()=>manageDrafts("purge"));
async function selectStage(stage){
 $("questionFilter").value=stage;
 state.selection.clear();
 const result=await loadQuestionPage(1,30);
 if(!result)return;
 state.selection=new Set(result.items.filter(q=>q.status===stage).map(q=>q.id));
 await loadQuestionPage(1);
}
async function selectReadyQuestions(){
 $("questionFilter").value="ready";
 state.selection.clear();
 const result=await loadQuestionPage(1,120);
 if(!result)return;
 state.selection=new Set(result.items.map(q=>q.id));
 await loadQuestionPage(1);
}
$("selectApproved").addEventListener("change",()=>{
 const action=$("selectApproved").value;
 if(action==="ready")selectReadyQuestions();
 else {state.selection=new Set(action==="visible"?filteredQuestions().slice(0,500).map(q=>q.id):[]);renderQuestions()}
 $("selectApproved").value="";
});
async function approveSelectedQuestions(){
 const ids=selectedForApproval();
 const selectedBefore=new Set(state.selection);
 if(!ids.length){notice("Chọn câu chờ duyệt trước.");return}
 const result=await run(()=>api("/api/approve",{ids}),"Đã duyệt "+ids.length+" câu.");
 if(result){
   state.selection=selectedBefore;
   $("questionFilter").value="ready";
   state.questionPage=1;
   await loadStatus();
   showPanel("questions");$("manualWorkspace").open=true;
 }
}
$("approve").addEventListener("click",approveSelectedQuestions);

async function startExport(batch){
 if(state.activeRender){notice("Đang xuất video. Chờ lượt hiện tại hoàn thành.","error");return}
 const ids=selectedApproved();
 if(!ids.length){notice("Chọn ít nhất một câu đã duyệt.");return}
 if(!await saveProduction())return;
 const theme=document.querySelector('input[name="theme"]:checked').value;
 const per_video=batch?Number($("perVideo").value):Math.min(6,ids.length);
 const result=await run(()=>api("/api/render/start",{
   ids,theme,per_video,with_voice:$("voice").checked,voice_engine:$("voiceEngine").value
 }));
 if(!result)return;
 state.activeRender=true;updateSelection();
 $("renderProgressPanel").style.display="block";
 $("manualExportDetails").open=true;
 $("renderProgressPanel").scrollIntoView({behavior:"smooth",block:"center"});
 $("renderProgressBar").value=0;
 $("renderProgressPercent").textContent="0%";
 $("renderProgressPhase").textContent="Đang bắt đầu xuất…";
 $("renderProgressCount").textContent="Đang tạo "+Math.ceil(ids.length/per_video)+" video";
 notice("Đã bắt đầu xuất. Xem phần trăm ngay bên dưới, không có cửa sổ terminal.");
 try{
   for(;;){
     await new Promise(resolve=>setTimeout(resolve,750));
     let report;
     try{report=await api("/api/render/progress?job_id="+encodeURIComponent(result.job_id))}
     catch(error){
       $("renderProgressPhase").textContent="Mất kết nối tạm thời, đang thử lại…";
       await new Promise(resolve=>setTimeout(resolve,1800));continue;
     }
     const pct=Math.max(0,Math.min(100,Number(report.percent)||0));
     $("renderProgressBar").value=pct;
     $("renderProgressPercent").textContent=pct+"%";
     $("renderProgressPhase").textContent=report.phase||"Đang xuất video";
     $("renderProgressCount").textContent=(report.videos||[]).length+" / "+report.total_videos+" MP4 đã hoàn thành";
     if(report.status==="completed"||report.status==="failed"){
       const created=report.videos||[];
       if(created.length){
         state.lastVideo=created[created.length-1];
         const name=state.lastVideo.replace(/^.*[\\\/]/,"");
         const link=$("videoDownload");link.href="/api/videos/"+encodeURIComponent(name);
         link.style.display="inline-flex";
         $("videoReady").textContent="Đã xuất "+created.length+" MP4. Video gần nhất: "+name;
         $("videoReady").style.display="block";
       }
       state.selection.clear();
       await loadStatus();
       $("questionFilter").value="ready";state.questionPage=1;await loadQuestionPage();
       if(created.length)$("crossVideo").value=state.lastVideo;
       notice(report.status==="completed"?
         "Đã xuất thành công "+created.length+" MP4.":
         "Đã lưu "+created.length+" MP4. Lỗi: "+report.error,
         report.status==="completed"?"success":"error");
       break;
     }
   }
 }finally{state.activeRender=false;updateSelection()}
}
// Manual video action

$("makeSelectedVideo").addEventListener("click",()=>startExport(true));
$("voice").addEventListener("change",()=>{
 $("voiceOptions").style.display=$("voice").checked?"flex":"none";
 $("voicePreview").style.display="none";
});
async function testVoice(language){
 if(state.activeRender){notice("Chờ hoặc tạm dừng sản xuất trước khi thử giọng.","error");return}
 const engine=$("voiceEngine").value;
 $("voiceStatus").textContent="Đang thử giọng "+(language==="vi"?"tiếng Việt":"tiếng Hàn")+"…";
 const result=await run(()=>api("/api/voice/test",{language,engine}));
 if(!result){
  $("voiceStatus").textContent="Không lấy được âm thanh. Thử chọn Google TTS hoặc kiểm tra kết nối mạng.";
  return;
 }
 const player=$("voicePreview");
 player.src=result.audio_url;
 player.style.display="block";
 $("voiceStatus").textContent="Đã tạo âm thanh mẫu. Bấm ▶ để nghe thử trước khi xuất MP4.";
 try{await player.play()}catch(error){/* User interaction can be required to play audio. */}
}
$("testVietnamese").addEventListener("click",()=>testVoice("vi"));
$("testKorean").addEventListener("click",()=>testVoice("ko"));
$("keyProvider").addEventListener("change",()=>{$("fileHint").textContent="File không ghi nhóm sẽ được nhập cho "+$("keyProvider").value+". File tối đa 64 KB."});
$("txtFile").addEventListener("change",()=>{const f=$("txtFile").files[0];$("fileHint").textContent=f?"Đã chọn: "+f.name+" ("+Math.round(f.size/1024)+" KB)":"Chưa chọn file TXT."});
async function readKeyFile(file){
 const bytes=new Uint8Array(await file.arrayBuffer());
 const encoding=bytes[0]===0xff&&bytes[1]===0xfe?"utf-16le":
                bytes[0]===0xfe&&bytes[1]===0xff?"utf-16be":"utf-8";
 return new TextDecoder(encoding,{fatal:true}).decode(bytes);
}
$("importFile").addEventListener("click",async()=>{
 const file=$("txtFile").files[0];
 if(!file){notice("Chọn file .txt trước khi nhập key.");return}
 if(!file.name.toLowerCase().endsWith(".txt")){notice("Chỉ hỗ trợ file .txt","error");return}
 if(file.size>65536){notice("File lớn hơn 64 KB. Hãy chia nhỏ file.","error");return}
 const result=await run(async()=>api("/api/keys/import",{text:await readKeyFile(file),provider:$("keyProvider").value,replace:$("replaceImportedKeys").checked}));
 if(result){await loadStatus();$("txtFile").value="";$("replaceImportedKeys").checked=false;
   notice((result.mode==="replace"?"Đã thay bộ key: ":"Đã thêm key: ")+Object.entries(result.imported).map(x=>x[0]+": "+x[1]+" key").join(", "),"success");
 }
});
$("saveManual").addEventListener("click",async()=>{
 const input=$("manualKeys");const text=input.value.trim();
 if(!text){notice("Nhập ít nhất một key hoặc chọn file TXT.");return}
 const result=await run(()=>api("/api/keys/import",{text:text,provider:$("keyProvider").value,replace:$("replaceImportedKeys").checked}));
 if(result){input.value="";$("replaceImportedKeys").checked=false;await loadStatus();notice(result.mode==="replace"?"Đã thay bộ key trên máy của bạn.":"Đã thêm key vào máy của bạn.","success")}
});
function currentModelProvider(){return $("modelProvider").value}
function selectedModelId(){
 const manual=$("modelManual").value.trim();
 return manual || $("modelSelect").value;
}
function populateModels(){
 const provider=currentModelProvider(),all=state.modelLists[provider]||[];
 const current=state.models[provider]||"",term=$("modelSearch").value.trim().toLowerCase();
 const sel=$("modelSelect"),previous=sel.value;
 sel.replaceChildren();
 const matching=all.filter(m=>(m.id+" "+m.label).toLowerCase().includes(term));
 const addOption=(id,label)=>{const op=make("option",label);op.value=id;sel.append(op)};
 if(!matching.length && !all.length && current) addOption(current,"Đang sử dụng: "+current);
 else if(!matching.length) addOption("","Không tìm thấy model phù hợp.");
 for(const item of matching){
   const suffix=item.free===true?" · miễn phí theo bảng giá API":"";
   addOption(item.id,item.id+suffix);
 }
 if(matching.some(m=>m.id===previous)) sel.value=previous;
 else if(matching.some(m=>m.id===current)) sel.value=current;
 else if(matching.length) sel.value=matching[0].id;
 $("modelCount").textContent=all.length
   ? "Hiển thị "+matching.length+" / "+all.length+" model · Model miễn phí có thể thay đổi quota."
   : "Chưa tải danh sách từ API. Bạn vẫn có thể nhập ID thủ công rồi kiểm tra.";
}
function updateModelPanel(){
 const provider=currentModelProvider();
 const model=state.models[provider]||"chưa chọn";
 const pool=state.providers[provider]||{},n=pool.keys||0;
 $("modelSummary").textContent="Đang dùng: "+model+" · "+n+" API key đã lưu cho "+provider+
   " · "+(pool.available_keys??n)+" sẵn sàng · "+(pool.cooling_keys||0)+" đang chờ hạn mức"+
   (pool.cooldown_seconds?" · có key dùng lại sau "+pool.cooldown_seconds+"s":"")+".";
 const keySelector=$("modelKeyIndex"),keep=keySelector.value;
 keySelector.replaceChildren();
 for(let i=1;i<=n;i++){const o=make("option","API key #"+i);o.value=String(i);keySelector.append(o)}
 if(n && Number(keep)<=n)keySelector.value=keep;
 if(!n){const o=make("option","Chưa có API key");o.value="";keySelector.append(o)}

 $("activeModels").textContent="Model đang dùng: "+
   ["gemini","groq","openrouter"].map(p=>p+": "+(state.models[p]||"chưa chọn")).join("  ·  ");
 populateModels();
}
$("modelProvider").addEventListener("change",()=>{
 $("modelSearch").value="";$("modelManual").value="";
 $("modelTestResult").style.display="none";
 updateModelPanel();
});
$("modelSearch").addEventListener("input",populateModels);
$("loadModels").addEventListener("click",async()=>{
 const provider=currentModelProvider();
 notice("Đang đọc danh sách model từ "+provider+"…");
 const result=await run(()=>api("/api/models?provider="+encodeURIComponent(provider)));
 if(!result)return;
 state.modelLists[provider]=result.models||[];
 $("modelManual").value="";
 updateModelPanel();
 $("modelKeyIndex").value=String(result.key_position);
 notice("Đã tải "+result.count+" model từ "+provider+" (kiểm tra bằng key thứ "+result.key_position+").","success");
});
$("testModel").addEventListener("click",async()=>{
 const provider=currentModelProvider(),model=selectedModelId();
 if(!model){notice("Vui lòng chọn hoặc nhập model ID.","error");return}
 notice("Đang kiểm tra model qua API (sẽ sử dụng một ít token).");
 const result=await run(()=>api("/api/models/test",{provider,model,key_position:Number($("modelKeyIndex").value)}));
 const line=$("modelTestResult");line.style.display="block";
 if(result){line.textContent="✅ "+model+" đã phản hồi thành công. Bạn có thể bấm Lưu model.";
   notice("Model "+model+" hoạt động với key #"+result.key_position+" của "+provider+".","success")}
 else line.textContent="Không kiểm tra được "+model+". Xem lỗi và thử model khác.";
});
$("saveModel").addEventListener("click",async()=>{
 const provider=currentModelProvider(),model=selectedModelId();
 if(!model){notice("Vui lòng chọn hoặc nhập model ID.","error");return}
 const result=await run(()=>api("/api/models/select",{provider,model}));
 if(!result)return;
 state.models[provider]=result.model;
 $("modelManual").value="";
 updateModelPanel();
 notice("Đã lưu "+provider+" → "+result.model+". Từ nay Studio sẽ sử dụng model này.","success");
});

function renderVideos(){

 const cross=$("crossVideo"),crossChosen=state.lastVideo||cross.value;
 cross.replaceChildren();const emptyCross=make("option","Chọn MP4");emptyCross.value="";cross.append(emptyCross);
 const meta=$("metadataVideoSelect"),metaChosen=meta.value;
 meta.replaceChildren();
 const defaultMeta=make("option","Chọn MP4 để ghi metadata");defaultMeta.value="";
 meta.append(defaultMeta);
 const library=$("videoLibrary");library.replaceChildren();
 $("libraryCount").textContent=state.videos.length+" video";
 const pages=Math.max(1,Math.ceil(state.videos.length/20));
 state.videoPage=Math.max(1,Math.min(state.videoPage||1,pages));
 $("videoPageInfo").textContent="Trang "+state.videoPage+"/"+pages;
 $("videoPrev").disabled=state.videoPage===1;$("videoNext").disabled=state.videoPage===pages;
 $("emptyVideos").style.display=state.videos.length?"none":"block";
 for(const [index,video] of state.videos.entries()){
   const crossOption=make("option",video.name+" · "+video.status);
   crossOption.value=video.path;cross.append(crossOption);
   const option=make("option",video.name+" · "+video.status);
   option.value=video.path;meta.append(option);
   if(index<(state.videoPage-1)*20||index>=state.videoPage*20)continue;
   const row=make("tr");
   const cover=make("td");
   if(video.thumbnail_available){
     const img=make("img");img.loading="lazy";
     img.src="/api/thumbnails/"+encodeURIComponent(video.name);
     img.alt="Khung mở đầu · "+(video.topic||video.name);
     img.style.cssText="width:52px;height:92px;object-fit:cover;border-radius:6px";
     cover.append(img);
   }else cover.append(make("small","Chưa có"));
   row.append(cover,make("td",video.name),make("td",video.topic||"Video cũ"),
              make("td",video.status==="rendered"?"Đã xuất":video.status==="scheduled"?"Đã lên lịch":video.status));
   const last=make("td"),a=make("a","↓ MP4");
   a.href="/api/videos/"+encodeURIComponent(video.name);a.download=video.name;
   last.append(a);
   if(video.thumbnail_available){
     const coverLink=make("a","↓ Thumbnail JPG");
     coverLink.href="/api/thumbnails/"+encodeURIComponent(video.name);
     coverLink.download=video.thumbnail_name;
     coverLink.style.cssText="display:block;margin-top:7px";
     last.append(coverLink);
   }
   row.append(last);library.append(row);
 }
 if(state.videos.some(v=>v.path===crossChosen))cross.value=crossChosen;
 if(state.videos.some(v=>v.path===metaChosen))meta.value=metaChosen;
 else if(state.videos.length)meta.value=state.videos[0].path;
}
$("videoPrev").addEventListener("click",()=>{state.videoPage--;renderVideos()});
$("videoNext").addEventListener("click",()=>{state.videoPage++;renderVideos()});
function productionPayload(){
 return {
  think:Number($("timingThink").value),reveal:Number($("timingReveal").value),
  transition:Number($("timingTransition").value),intro:Number($("timingIntro").value),
  width:Number($("videoWidth").value),fps:30,auto_metadata:$("autoMetadata").checked,
  sfx:$("enableSfx").checked,sfx_volume:Number($("sfxVolume").value),
  shorts_safe:$("shortsSafe").checked,
  logo_position:$("logoPosition").value,logo_scale:Number($("logoScale").value),
  logo_x:state.logoX,logo_y:state.logoY,
  metadata_title:$("metadataTitle").value.trim(),
  metadata_artist:$("metadataArtist").value.trim(),
  metadata_copyright:$("metadataCopyright").value.trim(),
  metadata_comment:$("metadataComment").value.trim()
 };
}
function updateProductionPanel(){
 const s=state.production||{};
 $("exportDir").value=s.export_dir||"";
 $("cacheDir").value=s.cache_dir||"";
 if(state.productionInit)return;
 const fields={
   timingThink:"think",timingReveal:"reveal",timingTransition:"transition",
   timingIntro:"intro",videoWidth:"width",sfxVolume:"sfx_volume",
   logoPosition:"logo_position",logoScale:"logo_scale",
   metadataTitle:"metadata_title",metadataArtist:"metadata_artist",
   metadataCopyright:"metadata_copyright",metadataComment:"metadata_comment"
 };
 for(const [id,key] of Object.entries(fields)){
   if(s[key]!==undefined)$(id).value=String(s[key]);
 }
 $("enableSfx").checked=s.sfx!==false;
 $("shortsSafe").checked=s.shorts_safe!==false;
 $("autoMetadata").checked=s.auto_metadata!==false;
 state.logoX=Number(s.logo_x??.82);
 state.logoY=Number(s.logo_y??.1);
 state.productionInit=true;
 positionLogoSprite();
}
async function saveProduction(){
 const result=await run(()=>api("/api/production/settings",productionPayload()));
 if(result){state.production=result;state.productionInit=false;updateProductionPanel();notice("Đã lưu cấu hình xuất video và SFX.","success")}
 return !!result;
}
$("saveProduction").addEventListener("click",saveProduction);
async function chooseFolder(kind){
 const result=await run(()=>api("/api/production/choose",{kind}));
 if(result&&!result.cancelled){
  state.production=result;state.productionInit=false;updateProductionPanel();
  await loadStatus();
  notice("Đã cập nhật thư mục "+(kind==="export_dir"?"xuất MP4":"cache TTS")+".","success");
 }
}
$("chooseExport").addEventListener("click",()=>chooseFolder("export_dir"));
$("chooseCache").addEventListener("click",()=>chooseFolder("cache_dir"));
$("uploadLogo").addEventListener("click",async()=>{
 const file=$("logoFile").files[0];
 if(!file){notice("Chọn ảnh logo trước.","error");return}
 if(file.size>2_000_000){notice("Logo tối đa 2 MB.","error");return}
 const data=await new Promise((resolve,reject)=>{
   const reader=new FileReader();
   reader.onload=()=>resolve(String(reader.result).split(",")[1]||"");
   reader.onerror=()=>reject(Error("Không thể đọc ảnh logo."));
   reader.readAsDataURL(file);
 });
 const response=await run(()=>api("/api/logo/upload",{base64:data}));
 if(response){
   $("logoFile").value="";
   state.production.has_logo=true;
   loadLogoSprite();
   notice("Logo đã được lưu. Kéo trực tiếp trên preview để chọn vị trí.","success");
 }
});

function loadLogoSprite(){
 const sprite=$("logoSprite");
 if(!state.production.has_logo){sprite.style.display="none";return}
 sprite.onload=()=>{sprite.style.display="block";positionLogoSprite()};
 sprite.src="/api/logo?v="+Date.now();
}
function positionLogoSprite(){
 const sprite=$("logoSprite");
 if(!sprite.naturalWidth||!sprite.naturalHeight||!state.production.has_logo)return;
 const scale=Number($("logoScale").value)||.15;
 const factor=Math.min(1,Math.max(28,540*scale)/sprite.naturalWidth,
                         90/sprite.naturalHeight);
 const w=sprite.naturalWidth*factor/540;
 const h=sprite.naturalHeight*factor/960;
 const position=$("logoPosition").value;
 let x=state.logoX, y=state.logoY;
 if(position!=="custom"){
   x=position.includes("left")?Math.min(1,24/Math.max(1,540*(1-w))):
                              Math.max(0,1-24/Math.max(1,540*(1-w)));
   y=position.startsWith("top")?Math.min(1,108/Math.max(1,960*(1-h))):
                               Math.max(0,1-62/Math.max(1,960*(1-h)));
 }
 sprite.style.width=(w*100)+"%";
 sprite.style.height=(h*100)+"%";
 sprite.style.left=(Math.max(0,Math.min(1,x))*(1-w)*100)+"%";
 sprite.style.top=(Math.max(0,Math.min(1,y))*(1-h)*100)+"%";
}
$("logoScale").addEventListener("input",positionLogoSprite);
$("logoPosition").addEventListener("change",positionLogoSprite);
let logoPointer=null;
$("logoSprite").addEventListener("pointerdown",event=>{
 if(event.button!==0)return;
 const frame=$("previewStage").getBoundingClientRect();
 const image=$("logoSprite").getBoundingClientRect();
 logoPointer={dx:event.clientX-image.left,dy:event.clientY-image.top};
 event.currentTarget.setPointerCapture(event.pointerId);
 event.preventDefault();
});
$("logoSprite").addEventListener("pointermove",event=>{
 if(!logoPointer)return;
 const frame=$("previewStage").getBoundingClientRect();
 const sprite=$("logoSprite");
 const img=sprite.getBoundingClientRect();
 if(frame.width<=0||frame.height<=0)return;
 // Pointer position is the top-left of the logo, clamped within the frame.
 state.logoX=Math.max(0,Math.min(1,(event.clientX-logoPointer.dx-frame.left)/
                                      Math.max(1,frame.width-img.width)));
 state.logoY=Math.max(0,Math.min(1,(event.clientY-logoPointer.dy-frame.top)/
                                      Math.max(1,frame.height-img.height)));
 $("logoPosition").value="custom";
 positionLogoSprite();
});
$("logoSprite").addEventListener("pointerup",event=>{
 if(!logoPointer)return;
 logoPointer=null;
 event.currentTarget.releasePointerCapture(event.pointerId);
 saveProduction();
});
$("logoSprite").addEventListener("pointercancel",()=>{logoPointer=null});
$("inspectMetadata").addEventListener("click",async()=>{
 const chosen=$("metadataVideoSelect").value;
 if(!chosen){notice("Chọn video MP4 để kiểm tra.","error");return}
 const name=chosen.replace(/^.*[\\/]/,"");
 const info=await run(()=>api("/api/videos/metadata/inspect",{video_name:name}));
 if(!info)return;
 const t=info.tags||{};
 $("metadataReport").textContent=
  (info.verified?"✓ MP4 có đầy đủ các trường quan trọng":"⚠ MP4 thiếu metadata")+
  " · Kiểu thẻ: "+info.layout+
  "\nTiêu đề: "+(t.title||"(chưa có)")+
  "\nTác giả: "+(t.artist||"(chưa có)")+
  "\nCopyright: "+(t.copyright||"(chưa có)")+
  "\nWebsite / Ghi chú: "+(t.comment||"(chưa có)")+
  "\nNăm: "+(t.date||"(chưa có)")+
  "\nWindows Explorer có thể không hiện ô Copyright dù FFprobe đọc được.";
});
$("repairMetadataBulk").addEventListener("click",async()=>{
 if(state.activeRender){notice("Đang render, không sửa metadata lúc này.","error");return}
 if(!confirm("Sửa metadata MP4 cũ trong kho video (tối đa 20 file mỗi lượt)? "+
             "Chỉ sửa file thiếu metadata/đang dùng thẻ mdta; bỏ qua file đang có lịch đăng. "+
             "Hãy đóng video trong trình phát trước khi thực hiện."))return;
 const result=await run(()=>api("/api/videos/metadata/repair_bulk",{
   confirmed:true,limit:20
 }));
 if(!result)return;
 $("metadataReport").textContent=
   "Đã quét: "+result.checked+
   " · Đã sửa: "+result.repaired.length+
   " · Đã tương thích: "+result.already_compatible.length+
   " · Bỏ qua: "+result.skipped.length+
   " · Lỗi: "+result.errors.length+
   (result.errors.length?"\n"+result.errors.map(x=>x.video+": "+x.reason).join("\n"):"");
 notice("Đã rà soát và sửa thẻ MP4 cũ. Bạn có thể kiểm tra lại một video.",
        result.errors.length?"error":"success");
 await loadStatus();
});
$("overwriteMetadata").addEventListener("click",async()=>{
 const video=$("metadataVideoSelect").value;
 if(!video){notice("Chọn MP4 cần ghi đè metadata trước.","error");return}
 if(!await saveProduction())return;
 const name=video.replace(/^.*[\\\/]/,"");
 const result=await run(()=>api("/api/videos/metadata",{video_name:name}));
 if(result){
   $("metadataReport").textContent="✓ Đã ghi thẻ MP4 ilst và đọc lại bằng FFprobe: "+
      result.tags.title+" | "+result.tags.artist+" | "+result.tags.copyright;
   notice("Đã ghi và xác minh metadata MP4.","success");
 }
});

let previewObjectUrl="";
async function previewFrame(showAnswer){
 if(!state.questions.length){notice("Chưa có câu hỏi để xem trước.");return}
 const first=state.questions.find(q=>state.selection.has(q.id))||state.questions[0];
 if(!await saveProduction())return;
 const theme=document.querySelector('input[name="theme"]:checked').value;
 const url="/api/preview?id="+encodeURIComponent(first.id)+
           "&theme="+encodeURIComponent(theme)+"&answer="+(showAnswer?"1":"0")+"&clean=1&v="+Date.now();
 const response=await fetch(url,{cache:"no-store"});
 if(!response.ok){
  const data=await response.json().catch(()=>({error:"Không tạo được preview"}));
  notice(data.error||"Lỗi xem trước.","error");return;
 }
 const objectUrl=URL.createObjectURL(await response.blob());
 const image=$("previewImage");
 image.onload=()=>{if(previewObjectUrl)URL.revokeObjectURL(previewObjectUrl);previewObjectUrl=objectUrl};
 image.src=objectUrl;
 $("previewStage").style.display="block";
 loadLogoSprite();
 $("previewHint").textContent=(showAnswer?"Đang hiện đáp án · ":"Đang đếm ngược · ")+first.question;
}
$("previewBefore").addEventListener("click",()=>previewFrame(false));
$("previewAfter").addEventListener("click",()=>previewFrame(true));

$("previewMotion").addEventListener("click",async()=>{
 if(state.activeRender){notice("Chờ hoặc tạm dừng sản xuất trước khi xem thử.","error");return}
 const q=state.questions.find(x=>state.selection.has(x.id))||state.questions[0];
 if(!q){notice("Chọn câu hỏi trước khi xem preview động.");return}
 if(!await saveProduction())return;
 const theme=document.querySelector('input[name="theme"]:checked').value;
 notice("Đang dựng preview ngắn cho một câu hỏi.");
 const result=await run(()=>api("/api/preview/clip",{id:q.id,theme,with_voice:$("voice").checked,voice_engine:$("voiceEngine").value}));
 if(result){
   const player=$("motionPreview");
   player.src=result.preview_url;
   player.style.display="block";
   player.load();
   notice("Đã tạo preview có đếm ngược và "+($("voice").checked?"giọng đọc Việt–Hàn.":"SFX.")+" Bấm ▶ để xem.","success");
 }
});

$("fbRedirect").textContent="http://127.0.0.1:"+location.port+"/api/facebook/oauth/callback";
$("fbConfigure").addEventListener("click",async()=>{
 const result=await run(()=>api("/api/facebook/oauth/configure",{app_id:$("fbAppId").value.trim(),app_secret:$("fbAppSecret").value.trim()}));
 if(result){$("fbAppSecret").value="";notice("Đã lưu Meta App. Có thể đăng nhập Facebook.","success")}
});
$("fbOAuth").addEventListener("click",async()=>{
 const popup=window.open("about:blank","thse-facebook-oauth");
 const result=await run(()=>api("/api/facebook/oauth/start",{}));
 if(result){if(popup)popup.location=result.authorization_url;else notice("Trình duyệt chặn cửa sổ đăng nhập. Cho phép popup rồi thử lại.","error")}
 else if(popup)popup.close();
});
$("fbLoadPages").addEventListener("click",async()=>{
 const result=await run(()=>api("/api/facebook/oauth/pages"));
 if(!result)return;
 const list=$("fbPages");list.replaceChildren();
 for(const page of result.pages){const option=make("option",page.name+" · "+page.id);option.value=page.id;list.append(option)}
 if(!result.pages.length)notice("Chưa có Page. Hoàn tất OAuth, kiểm tra quyền Page hoặc đăng nhập lại nếu phiên hết hạn.","error");
});
$("fbSelectPage").addEventListener("click",async()=>{
 const result=await run(()=>api("/api/facebook/oauth/select",{page_id:$("fbPages").value}));
 if(result){state.facebook=result;$("fbPages").replaceChildren();updateFacebookPanel();notice("Đã kết nối Fanpage.","success")}
});
function updateFacebookPanel(){
 const page=state.facebook||{},connected=page.connected===true;
 $("pageConnectionStatus").textContent=connected?
    "Đã xác minh đọc Page: "+page.page_name:"Chưa kết nối Page";
 $("pageId").value=connected?page.page_id:$("pageId").value;
 $("pageInfo").textContent=connected
   ?"Page: "+page.page_name+" · ID "+page.page_id+
     ". Đã kiểm tra quyền đọc. Quyền đăng chỉ xác minh sau khi Meta chấp nhận Reel."
   :"Cần Page Access Token và các quyền Meta phù hợp để đăng Reels. Chọn đăng nhập OAuth hoặc nhập Page token thủ công.";
 $("disconnectPage").disabled=!connected;

}
$("connectPage").addEventListener("click",async()=>{
 const page_id=$("pageId").value.trim(),token=$("pageToken").value.trim();
 if(!page_id||!token){notice("Nhập Page ID và Page Access Token trước.","error");return}
 const result=await run(()=>api("/api/facebook/connect",{page_id,token}));
 if(result){$("pageToken").value="";state.facebook=result;updateFacebookPanel();
   notice("Đã xác minh Page "+result.page_name+" qua Meta Graph API. Quyền đăng sẽ kiểm tra khi đăng.","success")}
});
$("disconnectPage").addEventListener("click",async()=>{
 if(!confirm("Ngắt kết nối Facebook Page? Lịch đã đặt sẽ không thể đăng cho tới khi kết nối lại."))return;
 const result=await run(()=>api("/api/facebook/disconnect",{}));
 if(result){state.facebook=result;updateFacebookPanel();notice("Đã ngắt kết nối Page.","success")}
});
$("generateSeo").addEventListener("click",async()=>{
 const path=$("crossVideo").value;
 if(!path){notice("Chọn một video đã xuất để phân tích SEO.","error");return}
 const name=path.replace(/^.*[\\\/]/,"");
 notice("AI đang đọc chủ đề/câu hỏi của video và soạn SEO…");
 const seo=await run(()=>api("/api/seo",{video_name:name}));
 if(seo){
   $("crossTitle").value=seo.title;
   $("crossCaption").value=seo.caption;
   notice("Đã tạo bản nháp SEO. Hãy kiểm tra tiêu đề và mô tả trước khi lên lịch.","success");
 }
});
function renderUpcomingEvents(){
 const list=state.upcomingEvents||[],first=list[0];
 $("eventCountdown").textContent=first?(first.days_until===0?"Hôm nay: "+first.name:
   "Còn "+first.days_until+" ngày đến "+first.name):"Không có dịp trong 45 ngày";
 $("eventDetails").textContent=first?(first.date+" · "+first.korean+
   " · Gợi ý: "+first.topics.slice(0,3).join(" • ")):
   "Nếu chưa có dịp phù hợp, Autopilot sẽ quay về chủ đề ngẫu nhiên.";
}
function updateAutopilotHistory(){
 const holder=$("autoHistory");holder.replaceChildren();
 const runs=(state.productionRuns||[]).filter(run=>run.plan?.mode==="autopilot");
 if(!runs.length){holder.append(make("p","Chưa có lượt sản xuất. Chọn số video rồi bấm Bắt đầu."));return}
 const labels={running:"Đang xử lý",completed:"Hoàn tất",paused:"Đã tạm dừng",partial:"Còn mục cần thử lại",blocked:"Cần kiểm tra kết nối",interrupted:"Có thể tiếp tục",failed:"Cần thử lại"};
 for(const run of runs.slice(0,15)){
  const panel=make("div");panel.className="queue-run";
  const items=run.results||[],done=items.filter(item=>item.video).length,total=run.plan.videos;
  panel.append(make("strong",done+"/"+total+" video · "+(labels[run.status]||run.status)));
  panel.append(make("p",new Date(run.created_at).toLocaleString("vi-VN"),"note"));
  if(run.durable && !["running","completed"].includes(run.status)){
   const button=make("button","Tiếp tục mục chưa xong","btn secondary small");
   button.addEventListener("click",async()=>{
    if(state.activeRender){notice("Đang có lượt sản xuất khác.","error");return}
    const reply=await runActionResume(run.id);if(reply)watchAutopilot(reply.job_id);
   });panel.append(button);
  }
  const details=make("details");details.append(make("summary","Chi tiết từng video"));
  for(const item of items){
   const name=item.slot?"Video "+item.slot:item.topic||"Chủ đề";
   const label=({completed:"Đã xong",rendered:"Đã xong",queued:"Đang chờ",retry_wait:"Chờ thử lại",failed:"Hết lượt thử",blocked:"Cần kiểm tra kết nối",running:"Đang xử lý"})[item.status]||item.status;
   details.append(make("p",name+" · "+(item.topic||"")+" · "+label+
      (item.attempts?" · lần "+item.attempts+"/"+item.max_attempts:"")+
      (item.reason?" · "+item.reason:""),"note"));
  }
  panel.append(details);holder.append(panel);
 }
}
async function runActionResume(id){return run(()=>api("/api/autopilot/resume",{job_id:id}))}
function updateMaintenance(cache){
 if(!cache)return;
 $("cacheSize").textContent=Number(cache.mb||0).toFixed(2)+" MB · "+Number(cache.files||0)+" file";
 $("cacheDetails").textContent="Bao gồm giọng đọc, mẫu TTS và preview sinh ra bởi Studio";
 const busy=state.activeRender||state.busy;
 $("cacheClear").disabled=busy;
 $("autoStart").disabled=busy;
 const container=$("runHistory");container.replaceChildren();
 const link=make("button","Mở hàng đợi sản xuất","btn secondary small");
 link.addEventListener("click",()=>showPanel("autopilot"));container.append(link);
}
$("cacheRefresh").addEventListener("click",async()=>{
 const data=await run(()=>api("/api/cache/status"));
 if(data){updateMaintenance(data.cache);notice("Đã cập nhật dung lượng cache.","success")}
});
$("cacheClear").addEventListener("click",async()=>{
 if(state.activeRender){notice("Đang xuất video, chưa thể xóa cache.","error");return}
 const days=Number($("cacheAge").value);
 if(!confirm("Xóa file cache TTS và preview "+(days?"cũ hơn "+days+" ngày":"được Studio nhận diện")+
             "? MP4 thành phẩm và dữ liệu vẫn giữ nguyên."))return;
 const result=await run(()=>api("/api/cache/clear",{older_than_days:days,confirmed:true}));
 if(result){
   $("cacheResult").textContent="Đã xóa "+result.deleted+" file, giải phóng "+result.freed_mb+" MB."+
                                 (result.errors?.length?" Có "+result.errors.length+" lỗi khi xóa.":"");
   updateMaintenance(result.remaining);
   notice("Dọn cache thành công.","success");
 }
});
async function watchAutopilot(id){
 state.autoCurrent=id;state.activeRender=true;updateSelection();
 $("autoStart").disabled=true;
 $("autoCancel").disabled=false;
 $("autoProgress").style.display="block";
 let networkErrors=0;
 try{
   for(;;){
     await new Promise(resolve=>setTimeout(resolve,850));
     let report;
     try{
       report=await api("/api/render/progress?job_id="+encodeURIComponent(id));
       networkErrors=0;
     }catch(exc){
       networkErrors++;
       $("autoPhase").textContent="Đang kết nối lại…";
       if(networkErrors>8){
         notice("Mất kết nối Studio. Lượt xuất vẫn lưu trong lịch sử.","error");
         break;
       }
       continue;
     }
     $("autoBar").value=Number(report.percent)||0;
     $("autoPercent").textContent=["completed","partial","failed","needs_review","cancelled","needs_retry","blocked"].includes(report.status)?
   ((report.videos||[]).length+"/"+report.total_videos+" MP4"):
   ((Number(report.percent)||0)+"%");
     $("autoPhase").textContent=report.phase||"Đang tạo video";
     $("autoCount").textContent=(report.videos||[]).length+" / "+report.total_videos+
                                 " video đã xuất";
     const elapsed=Number(report.elapsed_seconds)||0,waiting=Number(report.phase_elapsed_seconds)||0;
     $("autoTiming").textContent="Đã chạy "+Math.floor(elapsed/60)+"p "+(elapsed%60)+"s"+
       " · Bước hiện tại: "+waiting+"s"+
       (waiting>75?" · Chờ API/FFmpeg lâu. Có thể bấm Dừng an toàn.":"");
     if(report.status==="stopping") $("autoCancel").disabled=true;
     $("autoStatus").textContent=({needs_review:"Cần bổ sung câu hỏi",
        completed:"Đã xong",needs_retry:"Cần thử lại mục chưa xong",blocked:"Cần kiểm tra kết nối",partial:"Hoàn tất một phần",
        failed:"Lỗi kỹ thuật",running:"Đang xử lý",stopping:"Đang dừng",cancelled:"Đã dừng"}[report.status]||report.status);
     if(["completed","partial","failed","needs_review","interrupted","cancelled","needs_retry","blocked"].includes(report.status)){
       await loadStatus();
       notice("Autopilot: "+(report.videos||[]).length+" MP4 đã tạo. "+
              (report.status!=="completed"?"Bấm Tiếp tục ở lượt này để thử lại mục chưa xong; video đã xong được giữ.":""),
              report.status==="completed"?"success":"error");
       break;
     }
   }
 }finally{
   state.activeRender=false;state.autoCurrent="";
   $("autoStart").disabled=false;$("autoCancel").disabled=true;updateSelection();
   try{const latest=await api("/api/status");updateMaintenance(latest.cache)}catch(_){}
 }
}
$("autoCancel").addEventListener("click",async()=>{
 if(!state.autoCurrent || !confirm("Yêu cầu Autopilot dừng an toàn sau tác vụ hiện tại? Những MP4 đã xuất sẽ được giữ."))return;
 const reply=await run(()=>api("/api/autopilot/cancel",{job_id:state.autoCurrent}));
 if(reply){
   $("autoCancel").disabled=true;
   $("autoStatus").textContent="Đang dừng";
   notice("Đã gửi yêu cầu dừng. Tác vụ mạng/FFmpeg đang chạy sẽ kết thúc trước khi dừng.");
 }
});
$("autoStart").addEventListener("click",async()=>{
 if(state.activeRender){notice("Đang có lượt sản xuất khác.","error");return}
 if(!await saveProduction())return;
 const levels=$("autoLevels").value.split(",").map(n=>"TOPIK "+n);
 const formats=$("autoFormats").value==="mixed"?["từ vựng","hội thoại"]:["từ vựng"];
 const data=await run(()=>api("/api/autopilot/start",{
   videos:Number($("autoVideos").value),per_video:Number($("autoPerVideo").value),
   levels,formats,theme:$("autoTheme").value,
   with_voice:$("autoVoice").checked,voice_engine:$("voiceEngine").value,
   width:Number($("autoWidth").value),auto_seo:$("autoSeo").checked,
  event_mode:$("autoEventMode").value,qa_mode:$("autoQaMode").value,max_attempts:Number($("autoAttempts").value)
 }));
 if(data)watchAutopilot(data.job_id);
});
async function recoverActiveExport(){
 try{
   const report=await api("/api/render/active");
   if(report.job_id && !state.activeRender){
     if(report.mode==="repair"){showPanel("questions");$("manualWorkspace").open=true;watchRepair(report.job_id);return}
     showPanel("autopilot");
     watchAutopilot(report.job_id);
   }
 }catch(_){}
}
let publicationRequest=0;
async function loadPublications(page=state.publicationPage||1){
 const request=++publicationRequest;
 try{
   const result=await api("/api/publications?page="+page);
   if(request!==publicationRequest)return;
   state.publicationPage=result.page;
   state.publications=[...result.active,...result.history];
   $("publicationPageInfo").textContent=result.active.length+" lịch cần xử lý · Lịch sử trang "+result.page+" / "+result.pages+" · "+result.history_total+" mục";
   $("publicationPrev").disabled=result.page<=1;
   $("publicationNext").disabled=result.page>=result.pages;
   updatePlatforms();
 }catch(error){
   if(request===publicationRequest)notice("Không tải được lịch đăng: "+error.message,"error");
 }
}
$("publicationPrev").addEventListener("click",()=>loadPublications(state.publicationPage-1));
$("publicationNext").addEventListener("click",()=>loadPublications(state.publicationPage+1));
async function changePublication(post,action,when){
 const uncertain=action==="cancel"&&post.status==="needs_review";
 if(uncertain&&!confirm("Bạn đã kiểm tra bài đăng trên nền tảng và muốn huỷ lịch này?"))return;
 const result=await run(()=>api("/api/publication/manage",{
   id:post.id,legacy:post.legacy===true,action,when,
   confirmed:uncertain||action==="retry"}));
 if(result)await loadPublications();
}
function updatePlatforms(){
 const yt=state.youtube||{},ig=state.instagram||{};
 $("ytStatus").textContent=yt.connected?"Đã lưu OAuth":yt.oauth_status==="authorizing"?
      "Đang xác thực":yt.client_configured?"Đã nhập client JSON":"Chưa kết nối";
 $("ytInfo").textContent=yt.error||yt.note||
                         "Yêu cầu Google OAuth quyền youtube.upload và youtube.readonly.";
 $("igStatus").textContent=ig.connected?"Đã xác minh: "+(ig.username||ig.ig_id):"Chưa kết nối";
 $("igInfo").textContent=ig.note||"Cần Instagram Professional và URL video công khai";
 const rows=$("crossJobs");rows.replaceChildren();
 const posts=state.publications||[];
 for(const post of posts){
   const tr=make("tr");
   const thumbJob=(state.youtubeThumbJobs||[]).find(x=>x.video_path===post.video_path);
   const coverState=post.platform==="youtube"?
     (thumbJob?" · Thumbnail: "+({completed:"Đã gắn",pending:"Đang chờ",
       processing:"Đang xử lý",needs_review:"Cần kiểm tra"}[thumbJob.status]||thumbJob.status):
       (post.status==="submitted"?" · Thumbnail chưa có hoặc chưa tạo hàng đợi":"")):
     (post.platform==="instagram"?" · JPG lưu để dùng riêng":"");
   tr.append(make("td",post.platform),make("td",post.video_path.split(/[\\/]/).pop()),
             make("td",new Date(post.publish_at).toLocaleString("vi-VN")),
             make("td",post.status+coverState+(post.error?" · "+post.error:"")));
   const actions=make("td");
   if(["scheduled","needs_review","cancelled"].includes(post.status)){
     const cancelling=post.status==="scheduled";
     const button=make("button",cancelling?"Huỷ lịch":"Đã kiểm tra, cho đăng lại");
     let timeInput;
     if(!cancelling){
       timeInput=make("input");
       timeInput.type="datetime-local";
       timeInput.setAttribute("aria-label","Thời gian đăng lại theo giờ trên máy");
       const next=new Date(Date.now()+300000);
       timeInput.value=new Date(next.getTime()-next.getTimezoneOffset()*60000).toISOString().slice(0,16);
       actions.append(timeInput);
       if(!post.target_key){
         button.disabled=true;
         actions.append(make("small","Lịch cũ chưa gắn tài khoản. Huỷ và tạo lịch mới sau khi kiểm tra đúng Page/tài khoản."));
       }
     }
     button.onclick=async()=>{
       let when;
       if(!cancelling){
         const date=new Date(timeInput.value);
         if(!timeInput.value||!Number.isFinite(date.getTime())||date.getTime()<=Date.now()){
           notice("Chọn thời gian đăng lại trong tương lai.","error");return;
         }
         if(!confirm("Bạn đã kiểm tra trên nền tảng và xác nhận video này cần được đăng lại?"))return;
         when=date.toISOString();
       }
       await changePublication(post,cancelling?"cancel":"retry",when);
     };
     actions.append(button);
     if(post.status==="needs_review"){
       const cancel=make("button","Đã kiểm tra, huỷ lịch");
       cancel.onclick=()=>changePublication(post,"cancel");
       actions.append(cancel);
     }
   }
   tr.append(actions);
   rows.append(tr);
 }
}
$("ytImport").addEventListener("click",async()=>{
 const file=$("ytClientFile").files[0];
 if(!file||file.size>64_000){notice("Chọn JSON OAuth Desktop client tối đa 64 KB.","error");return}
 try{
   const client=JSON.parse(await file.text());
   const result=await run(()=>api("/api/youtube/configure",{client}));
   if(result){state.youtube=result;updatePlatforms();notice("Đã lưu cấu hình Google OAuth.","success")}
 }catch(error){notice("OAuth JSON không hợp lệ: "+error.message,"error")}
});
$("ytConnect").addEventListener("click",async()=>{
 const result=await run(()=>api("/api/youtube/connect",{}));
 if(!result)return;
 state.youtube=result;updatePlatforms();
 notice("Google OAuth đang mở trong trình duyệt. Hoàn tất quyền youtube.upload và youtube.readonly.");
 for(let i=0;i<120;i++){
   await new Promise(resolve=>setTimeout(resolve,1500));
   let info;
   try{info=await api("/api/platform/status")}catch(_){continue}
   state.youtube=info.youtube;updatePlatforms();
   if(info.youtube.oauth_status==="connected"||info.youtube.oauth_status==="error"){
     notice(info.youtube.oauth_status==="connected"?"YouTube OAuth đã kết nối.":"OAuth thất bại: "+info.youtube.error,
            info.youtube.oauth_status==="connected"?"success":"error");
     break;
   }
 }
});
$("ytDisconnect").addEventListener("click",async()=>{
 if(!confirm("Ngắt OAuth YouTube trên máy?"))return;
 const data=await run(()=>api("/api/youtube/disconnect",{}));
 if(data){state.youtube=data;updatePlatforms();notice("Đã ngắt YouTube.","success")}
});
$("igConnect").addEventListener("click",async()=>{
 const data=await run(()=>api("/api/instagram/connect",{
    ig_id:$("igId").value.trim(),token:$("igToken").value.trim()
 }));
 if(data){$("igToken").value="";state.instagram=data;updatePlatforms();
          notice("Đã xác minh Instagram, quyền đăng sẽ được kiểm tra khi đăng.","success")}
});
$("igDisconnect").addEventListener("click",async()=>{
 if(!confirm("Ngắt kết nối Instagram?"))return;
 const data=await run(()=>api("/api/instagram/disconnect",{}));
 if(data){state.instagram=data;updatePlatforms();notice("Đã ngắt Instagram.","success")}
});
function crossPlatformUI(){
 const instagram=document.querySelector('#crossPlatform input[value="instagram"]').checked;
 $("crossUrlField").style.display=instagram?"block":"none";
 $("crossPrivacyField").style.display=document.querySelector('#crossPlatform input[value="youtube"]').checked?"block":"none";
}
$("crossPlatform").addEventListener("change",crossPlatformUI);
crossPlatformUI();
$("crossVideo").addEventListener("change",()=>{
 const item=state.videos.find(v=>v.path===$("crossVideo").value);
 const cover=$("crossThumbnail"),link=$("crossThumbDownload");
 cover.style.display="none";link.style.display="none";
 if(!item)return;
 $("crossTitle").value=(item.seo_title||item.topic||"Từ vựng tiếng Hàn").slice(0,100);
 $("crossCaption").value=item.seo_caption||"Học tiếng Hàn cùng Tiếng Hàn So Easy! #tienghansoeasy #shorts";
 if(item.thumbnail_available){
   const uri="/api/thumbnails/"+encodeURIComponent(item.name);
   cover.src=uri;cover.style.display="block";
   link.href=uri;link.download=item.thumbnail_name;link.style.display="inline-block";
 }
});
async function schedulePlatforms(publishNow){
 const video=$("crossVideo").value,when=$("crossAt").value;
 const platforms=Array.from(document.querySelectorAll('#crossPlatform input:checked')).map(x=>x.value);
 if(!video||!platforms.length||(!publishNow&&!when)){notice("Chọn MP4, nền tảng và giờ đăng (nếu lên lịch).","error");return}
 if(!publishNow&&(!Number.isFinite(new Date(when).getTime())||new Date(when)<=new Date())){notice("Giờ đăng phải ở tương lai.","error");return}
 if(publishNow&&!confirm("Gửi video ngay tới: "+platforms.join(", ")+"?"))return;
 $("crossSchedule").disabled=true;$("crossPublishNow").disabled=true;
 try{
 const result=await run(()=>api("/api/platforms/schedule",{
  platforms,video_name:video,
  title:$("crossTitle").value.trim(),caption:$("crossCaption").value.trim(),
  publish_now:publishNow,scheduled_at:publishNow?"":new Date(when).toISOString(),
  public_url:$("crossUrl").value.trim(),privacy:$("crossPrivacy").value
 }));
 if(result){await loadStatus();notice("Đã tạo tác vụ cho "+Object.keys(result.jobs).join(", ")+". Theo dõi kết quả từng nền tảng bên dưới; giữ Studio chạy.","success")}
 }finally{$("crossSchedule").disabled=false;$("crossPublishNow").disabled=false}
}
$("crossSchedule").addEventListener("click",()=>schedulePlatforms(false));
$("crossPublishNow").addEventListener("click",()=>schedulePlatforms(true));
$("copyTikTokCaption").addEventListener("click",async()=>{
 const contents=$("crossCaption").value.trim();
 if(!contents){notice("Nhập mô tả ở ô phía trên trước.","error");return}
 try{await navigator.clipboard.writeText(contents);
     notice("Đã sao chép mô tả TikTok. Dùng MP4 trong kho video.","success")}
 catch(_){notice("Không truy cập được clipboard. Sao chép mô tả thủ công.","error")}
});
$("testKrdict").addEventListener("click",async()=>{
 $("krdictResult").textContent="Đang gọi trực tiếp KRDict để kiểm tra key và nghĩa Việt…";
 const data=await run(async()=>{
  try{return await api("/api/krdict/test",{})}
  catch(err){$("krdictResult").textContent=err.message;throw err}
 });
 if(!data)return;
 $("krdictResult").textContent=data.message;
 notice(data.message,data.has_vietnamese?"success":"error");
});
async function watchRepair(id){
 state.activeRender=true;updateSelection();
 try{
  for(;;){
   const report=await api("/api/render/progress?job_id="+encodeURIComponent(id));
   $("repairStatus").textContent=report.phase||"Đang tự sửa câu…";
   if(["completed","failed"].includes(report.status)){
    await loadStatus();
    const lines=(report.results||[]).map(row=>{
     const changes=(row.changes||[]).filter(change=>ANSWER_FIELDS.includes(change.field)||
       (row.replaced&&["question","clue"].includes(change.field)));
     return changes.length?(row.replaced?"Thay câu cùng chủ đề: ":"")+changes.map(change=>change.before+" → "+change.after).join("; "):
       (row.repair_issues||row.issues||[]).join("; ");
    }).filter(Boolean);
    $("repairStatus").textContent=(report.phase||report.error)+". "+lines.join(" | ")+
       " · Câu đạt nằm trong bộ lọc Đã duyệt; câu chưa sửa được giữ nguyên.";
    notice(report.phase||report.error,(report.results||[]).some(row=>row.status==="verified")?"success":"error");break;
   }
   await new Promise(resolve=>setTimeout(resolve,1000));
  }
 }catch(error){$("repairStatus").textContent="Mất kết nối: "+error.message+". Tác vụ vẫn chạy; tải lại trang để kết nối lại."}
 finally{state.activeRender=false;updateSelection()}
}
async function startRepair(selected){
 if(state.activeRender){notice("Đang có tác vụ khác.","error");return}
 const ids=Array.from(state.selection).filter(id=>{
  const q=state.questions.find(row=>row.id===id);return q&&["draft","auto_approved","approved"].includes(q.status);
 });
 if(selected&&(!ids.length||ids.length>6)){notice("Chọn 1–6 câu chưa xuất để tự sửa.","error");return}
 const reply=await run(()=>api("/api/answers/repair",selected?{ids}:{}));
 if(reply)watchRepair(reply.job_id);
}
$("repairSelected").addEventListener("click",()=>startRepair(state.selection.size>0));
$("generateOldThumbnails").addEventListener("click",async()=>{
 const answer=await run(()=>api("/api/thumbnails/legacy",{limit:20,theme:$("autoTheme").value}));
 if(!answer)return;
 await loadStatus();
 notice("Đã tạo "+answer.made.length+" JPG · Đã có "+answer.existing.length+
        " · Lỗi "+answer.errors.length,
        answer.errors.length?"error":"success");
});
async function loadStatus(){
 const data=await api("/api/status");
 state.batches=data.batches||[];
 const memory=data.question_memory||{};
 $("legacyDataDirectory").textContent="Thư mục dữ liệu app đang dùng: "+(data.data_directory||"xem đường dẫn file nhớ bên trên");
 $("memorySummary").textContent=Number(memory.questions_seen||0)+" câu đã nhớ · "+Number(memory.prompts||0)+" cách hỏi · "+Number(memory.answers||0)+" đáp án";
 const backup=memory.automatic_backup||{};
 $("memoryBackup").textContent=backup.exists?"Bản nhớ tự động: "+backup.path+" · "+
   (Number(backup.bytes)/1024).toFixed(1)+" KB · cập nhật "+new Date(backup.updated_at).toLocaleString("vi-VN"):
   "Chưa có bản nhớ tự động.";
 state.productionRuns=data.production_runs||[];
 state.upcomingEvents=data.upcoming_events||[];
 state.youtube=data.youtube||{};state.instagram=data.instagram||{};
 state.youtubeThumbJobs=data.youtube_thumbnails||[];
 state.videos=data.videos||[];
 state.production=data.production||{};state.facebook=data.facebook||{};
 state.providers=data.providers||{};
 state.models=data.models||{};


 $("statVideos").textContent=state.videos.length;
 $("statKeys").textContent=["gemini","groq","openrouter"].reduce(
   (sum,p)=>sum+(state.providers[p]?.keys||0),0);
 for(const p of ["gemini","groq","openrouter","krdict"]){
   $("key"+p.charAt(0).toUpperCase()+p.slice(1)).textContent=(state.providers[p]||{}).keys||0;
 }
 $("setupTip").style.display=Number($("statKeys").textContent)?"none":"block";

 renderBatches();renderQuestions();renderVideos();updateModelPanel();updateQaLogRuns();
 updateProductionPanel();updateFacebookPanel();updateAutopilotHistory();updatePlatforms();updateMaintenance(data.cache);renderUpcomingEvents();
 await Promise.all([loadQuestionPage(),loadPublications()]);
}
$("memoryImport").addEventListener("click",()=>run(async()=>{
 const file=$("memoryFile").files[0];
 if(!file||file.size>8000000)throw new Error("Chọn bản sao lưu JSONL / JSONL.gz không quá 8 MB.");
 let payload;
 if(file.name.toLowerCase().endsWith(".gz")){
  const data=await new Promise((resolve,reject)=>{
   const reader=new FileReader();reader.onload=()=>resolve(String(reader.result).split(",")[1]);
   reader.onerror=()=>reject(new Error("Không đọc được file bộ nhớ."));reader.readAsDataURL(file);
  });
  payload={gzip_base64:data};
 }else payload={text:await file.text()};
 const result=await api("/api/memory/import",payload);
 notice("Đã gộp "+result.added+" mục; lịch sử cũ được giữ nguyên.","success");
 await loadStatus();
}));
let qaLogAfter=null,qaLogBefore=null,qaLogBusy=false,qaLogVersion=0,qaLogTimer=null,qaLogHistory=false;
function updateQaLogRuns(){
 const select=$("qaLogRun"),keep=select.value;
 const all=make("option","Tất cả lượt và kiểm chứng thủ công");all.value="";select.replaceChildren(all);
 for(const run of state.productionRuns){
  const option=make("option",new Date(run.created_at).toLocaleString("vi-VN")+" · "+run.id.slice(0,8));
  option.value=run.id;select.append(option);
 }
 if(Array.from(select.options).some(option=>option.value===keep))select.value=keep;
}
function qaEvidenceNode(word,evidence,displayed){
 const box=make("div",undefined,"qa-log-evidence");
 box.append(make("strong",word),make("div","Nghĩa KRDict: "+(evidence.translations||[]).join("; ")));
 if(displayed)box.append(make("div","Nghĩa đang dùng: "+displayed));
 box.append(make("div","Điểm khớp nghĩa hiển thị: "+(evidence.match_to_displayed_meaning??"—")+
   " · Điểm khớp câu hỏi: "+(evidence.match_to_clue??"—")));
 for(const code of evidence.headword_codes||[]){
  if(!/^\d+$/.test(String(code)))continue;
  const link=make("a","Mục từ #"+code+" ↗ ");
  link.href="https://krdict.korean.go.kr/kor/dicSearch/SearchView?ParaWordNo="+encodeURIComponent(code);
  link.target="_blank";link.rel="noopener noreferrer";box.append(link);
 }
 const access=evidence.access||({true:"cache",false:"api"}[String(evidence.cache_hit)])||"unknown";
 box.append(make("div","Nguồn: "+({api:"API KRDict trực tiếp",cache:"Cache KRDict",skipped:"Không tra tiếp do dịch vụ chưa sẵn sàng",error:"Lỗi truy cập KRDict",unknown:"Không có thông tin API/cache"}[access]||access)));
 if(evidence.fetched_at)box.append(make("div","Dữ liệu được lấy/cập nhật: "+new Date(evidence.fetched_at).toLocaleString("vi-VN")));
 if(evidence.reason)box.append(make("div","Chi tiết: "+evidence.reason));
 return box;
}
function qaLogNode(event){
 const labels={verification_started:"Bắt đầu kiểm chứng KRDict",choice_started:"Đang tra mục từ",
  choice_result:event.passed?"Đáp án ĐẠT quy tắc KRDict":"Đáp án CHƯA ĐẠT",
  verification_result:event.passed?"Ứng viên ĐẠT · chờ lưu":"Ứng viên CHƯA ĐẠT",
  qa_saved:event.passed?"KRDict kiểm chứng cuối cùng: ĐẠT · câu đã lưu":"KRDict kiểm chứng cuối cùng: CHƯA ĐẠT",
  render_gate_passed:"KRDict kiểm chứng cuối cùng: ĐẠT · cho phép dựng",render_blocked:"KRDict kiểm chứng cuối cùng: CHƯA ĐẠT · chặn dựng",
  render_completed:"Đã dựng MP4 từ các câu đạt KRDict",render_failed:"Dựng MP4 thất bại",
  verification_interrupted:"Kiểm chứng bị gián đoạn · chưa có kết luận"};
 const node=make("details",undefined,"qa-log-entry");node.dataset.eventId=String(event.id);
 const summary=make("summary",new Date(event.created_at).toLocaleTimeString("vi-VN")+" · "+
  (labels[event.kind]||event.kind)+" · "+(event.word||event.video||event.clue||""),
  event.passed===true?"qa-log-pass":event.passed===false?"qa-log-fail":"");
 node.append(summary);
 node.append(make("div",[event.topic,event.level,event.question_id?"Câu #"+event.question_id:"",
   event.run_id?"Lượt #"+event.run_id:""].filter(Boolean).join(" · "),"note"));
 if(event.content_digest)node.append(make("div","Mã nội dung: "+event.content_digest,"note"));
 if(event.attempt_id)node.append(make("div","Lần kiểm chứng: "+event.attempt_id,"note"));
 if(event.word&&event.kind==="choice_result")node.append(qaEvidenceNode(event.word,event,event.displayed_meaning));
 if(event.confirmed!==undefined)node.append(make("div",event.confirmed+"/4 nguyên mục từ có mã và nghĩa Việt"));
 if(event.issues?.length)node.append(make("div",event.issues.join(" · ")));
 for(const [word,entry] of Object.entries(event.evidence||{}))node.append(qaEvidenceNode(word,entry));
 for(const question of event.manifest||[]){
  const evidence=make("details");evidence.append(make("summary",question.clue+" · Câu #"+question.question_id));
  evidence.append(make("div","QA v"+question.qa_version+" · "+question.final_validator+" · Đã lưu lúc "+
    new Date(question.reviewed_at).toLocaleString("vi-VN")),make("div","Mã nội dung: "+question.content_digest,"note"));
  for(const [word,entry] of Object.entries(question.evidence||{}))evidence.append(qaEvidenceNode(word,entry));
  node.append(evidence);
 }
 const download=make("button","Tải bằng chứng JSON","btn outline small");download.type="button";
 download.addEventListener("click",()=>{
  const url=URL.createObjectURL(new Blob([JSON.stringify(event,null,2)],{type:"application/json"}));
  const link=make("a");link.href=url;link.download="KRDict-event-"+event.id+".json";link.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
 });
 node.append(download);return node;
}
async function loadQaLog(older=false){
 if(qaLogBusy)return;
 clearTimeout(qaLogTimer);qaLogBusy=true;$("qaLogOlder").disabled=true;
 const version=qaLogVersion;
 let more=false;
 try{
  const query=new URLSearchParams({limit:"100",run_id:$("qaLogRun").value,final_only:"1"});
  if(older&&qaLogBefore!==null)query.set("before",String(qaLogBefore));
  else if(qaLogAfter!==null)query.set("after",String(qaLogAfter));
  const reply=await api("/api/qa-log?"+query);
  if(version!==qaLogVersion)return;
  const holder=$("qaLogRows");
  if(older){qaLogHistory=true;holder.replaceChildren()}
  else if(qaLogAfter===null)holder.replaceChildren();
  for(const event of reply.events)holder.prepend(qaLogNode(event));
  if(!older)qaLogAfter=reply.next_after;
  while(holder.children.length>300)holder.lastElementChild.remove();
  qaLogBefore=Number(holder.lastElementChild?.dataset.eventId)||reply.next_before||null;
  more=!older&&reply.has_more&&query.has("after");
  if(!holder.children.length)holder.append(make("p","Chưa có kết quả kiểm chứng cuối cùng cho lựa chọn này.","note"));
  $("qaLogStatus").textContent=qaLogHistory?"Lịch sử · bấm Về trực tiếp để theo dõi":"Trực tiếp · "+new Date().toLocaleTimeString("vi-VN");
 }catch(error){
  if(version===qaLogVersion)$("qaLogStatus").textContent="Mất kết nối log · sẽ thử lại; giữ dữ liệu đã nhận";
 }finally{
  qaLogBusy=false;$("qaLogOlder").disabled=!qaLogBefore;
  if(version!==qaLogVersion)qaLogTimer=setTimeout(()=>loadQaLog(),0);
  else if(!qaLogHistory)qaLogTimer=setTimeout(()=>loadQaLog(),more?50:1500);
 }
}
function resetQaLog(){
 qaLogVersion++;qaLogAfter=null;qaLogBefore=null;qaLogHistory=false;
 clearTimeout(qaLogTimer);$("qaLogRows").replaceChildren();loadQaLog();
}
$("qaLogRun").addEventListener("change",resetQaLog);
$("qaLogLatest").addEventListener("click",resetQaLog);
$("qaLogOlder").addEventListener("click",()=>loadQaLog(true));
async function initialize(){
 loadQaLog();
 try{await Promise.all([loadStatus(),chooseTopic(false)]);await recoverActiveExport()}
 catch(error){notice("Không tải được dữ liệu Studio: "+error.message,"error")}
}
initialize();
})();
