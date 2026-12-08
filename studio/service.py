"""Production workflow: batches, media render, preview, cache and SEO drafts."""
from datetime import date
import io
import json
import os
from pathlib import Path
import uuid
import threading
from functools import wraps
from contextvars import ContextVar
from contextlib import contextmanager

_MEDIA_REQUEST=ContextVar("media_request",default=False)

_PRODUCTION=ContextVar("production_task",default=None)

from .ai import fallback,ai_progress
from .database import DuplicateQuestion,Store
from .facebook import credentials
from .production import Production
from .quiz import TOPICS, daily_plan, choose_random_topic
from .renderer import render,draw_frame
from .naming import video_name
from .cache_manager import CacheManager
from .error_safety import safe_error
from .secret_registry import refresh_environment_secrets
from .qa_audit import qa_subject, record_saved, content_digest, current_subject


def audited_question(method):
    @wraps(method)
    def wrapped(self,qid,*args,**kwargs):
        with qa_subject(qid,_PRODUCTION.get()):
            return method(self,qid,*args,**kwargs)
    return wrapped

def media_operation(method):
    """Exclude cleanup/metadata/preview while media files are being written."""
    @wraps(method)
    def guarded(self,*args,**kwargs):
        if not self._media_lock.acquire(blocking=not _MEDIA_REQUEST.get()):
            raise ValueError("Đang xử lý video hoặc giọng đọc. Hãy chờ tác vụ hiện tại hoàn thành.")
        try:
            return method(self,*args,**kwargs)
        finally:
            self._media_lock.release()
    return guarded

class Service:
    def __init__(self,root="data"):
        refresh_environment_secrets()
        self.root=Path(root).resolve()
        self.root.mkdir(parents=True,exist_ok=True)
        self._media_lock=threading.RLock()
        self._dictionary_banks={}
        os.environ["THSE_KEYS_FILE"]=str(self.root/"keys.local.json")
        os.environ["THSE_MODELS_FILE"]=str(self.root/"models.local.json")
        os.environ["THSE_FACEBOOK_PATH"]=str(self.root/"facebook.local.json")
        self.production=Production(self.root)
        self.store=Store(self.root/"studio.sqlite3")
        self.store.restore_memory_backup()
        self.store.save_memory_backup()

    @contextmanager
    def production_scope(self,task):
        token=_PRODUCTION.set(task)
        try:yield
        finally:_PRODUCTION.reset(token)

    def prepare_production_task(self,task):
        self.store.discard_task_questions(task['id'])
        self.discard_production_output(task)

    def discard_production_output(self,task):
        # This reserved path belongs to this persisted task. A registry entry
        # is never removed; it is the durable completion checkpoint.
        config=self.production.settings()
        for folder in dict.fromkeys([config['export_dir'],*config.get('export_history',[])]):
            path=Path(folder)/task['output_name']
            if path.exists():
                try:self.store.get_video(path)
                except ValueError:path.unlink()
                else:raise ValueError('Video đã được ghi nhận; không dựng trùng')

    def upcoming_events(self,window_days=45):
        from .events import upcoming_events
        return upcoming_events(window_days=window_days)

    def suggest_topic(self,exclude=None,level="TOPIK 1"):
        return {"topic":choose_random_topic(self.store.topic_counts(),exclude),
                "level":level,"topics_available":len(TOPICS)}

    def generate_random(self,level="TOPIK 1",count=6,exclude=None):
        plan=self.suggest_topic(exclude,level)
        return {"plan":plan,**self.generate(plan["topic"],level,count)}

    def generate(self,topic,level,count=6,fmt="từ vựng",providers=None):
        from .run_limits import check_budget,budget_active,BudgetExpired,RunCancelled
        if not 1<=count<=30:raise ValueError("Số câu mỗi lần phải từ 1 tới 30.")
        accepted=[];errors=[];duplicates=0;batch_id=uuid.uuid4().hex[:12]
        task=_PRODUCTION.get()
        retry_after=0;blocked=False
        for attempt in range(2 if budget_active() else 3):
            check_budget()
            remaining=count-len(accepted)
            if remaining<=0:break
            try:
                provider,rows=fallback(topic,level,min(30,remaining if task else remaining+min(remaining,4)),
                                       self.store.recent_prompts(50),fmt,providers)
            except (BudgetExpired,RunCancelled):
                raise
            except Exception as exc:
                errors.append(safe_error(exc))
                retry_after=max(retry_after,getattr(exc,'retry_after',0))
                blocked=not getattr(exc,'retryable',True)
                break
            for quiz in rows:
                try:accepted.append(self.store.insert_question(quiz,provider,batch_id,production_task=task["id"] if task else ""))
                except DuplicateQuestion:duplicates+=1
                if len(accepted)>=count:break
        self.store.log("generation",f"{topic}: accepted={len(accepted)}/{count}, batch={batch_id}")
        return {"accepted":accepted,"requested":count,"batch_id":batch_id,"duplicates":duplicates,
                "errors":errors,"retry_after":retry_after,"blocked":blocked,"message":"Review each Korean answer before rendering."}

    @media_operation
    @audited_question
    def verify_generated(self,qid,mode="strict"):
        from .review import verify_quiz
        question=self.store.get_questions([qid])[0]
        origin=self.store.get_question_provider(qid)
        report=verify_quiz(question,self.store,origin,mode=mode)
        self.store.set_question_qa(qid,report["outcome"],report,expected=question)
        record_saved(self.store,qid,question,report)
        return {"id":qid,"status":report["outcome"],
                "blocked":report.get('blocked',False),"retry_after":report.get('retry_after',0),
                "tier":report.get("tier","needs_review"),
                "issues":report.get("issues",[]),
                "dictionary":report.get("dictionary",{}),
                "dictionary_confirmed":report.get("dictionary_confirmed",0),
                "reviewer":report.get("reviewer",{})}

    @media_operation
    def verify_pending_questions(self,limit=8,mode="strict"):
        if not isinstance(limit,int) or not 1<=limit<=12:
            raise ValueError("Chỉ kiểm tra tối đa 12 câu mỗi lượt")
        # Also re-verify pre-v1.2 auto-approved questions lacking an audit.
        drafts=self.store.pending_verification(limit)
        results=[]
        for row in drafts[:limit]:
            try:results.append(self.verify_generated(row["id"],mode))
            except Exception as exc:
                explanation=type(exc).__name__
                # Failed/stale checks must not overwrite a newer successful QA.
                # verify_generated commits only when its content snapshot matches.
                results.append({"id":row["id"],"status":"unavailable",
                                "issues":[explanation]})
        return {"processed":len(results),"verified":sum(x["status"]=="verified" for x in results),
                "results":results,"mode":mode}

    @media_operation
    @audited_question
    def repair_generated(self,qid,initial=None,progress=None):
        from .repair import repair_quiz,replace_in_topic
        from .dictionary_bank import repair_from_bank
        from .run_limits import topic_budget,budget_active
        from contextlib import nullcontext
        before=self.store.repair_source(qid)
        with (nullcontext() if budget_active() else topic_budget(120)),ai_progress(progress):
            if initial and initial.get('reviewer',{}).get('failure_kind')=='format':
                final=self.verify_generated(qid,mode='strict')
                return {**final,'repaired':False}
            initial=initial or self.verify_generated(qid,mode='strict')
            if initial['status']=='verified':
                return {**initial,'repaired':False}
            if initial.get('blocked') or initial.get('retry_after'):
                return {**initial,'repaired':False,'repair_issues':['Chờ dịch vụ kiểm chứng phục hồi; giữ nguyên câu và đáp án.']}
            bank_key=(before.topic,before.level)
            if bank_key not in self._dictionary_banks:
                if len(self._dictionary_banks)>=8:self._dictionary_banks.pop(next(iter(self._dictionary_banks)))
                self._dictionary_banks[bank_key]={'entries':{},'loaded':False}
            candidate,report,failures=repair_from_bank(before,self.store,
                self.store.get_question_provider(qid),progress=progress,source_id=qid,
                bank_state=self._dictionary_banks[bank_key])
            def held(report):
                return bool(report and (report.get('blocked') or report.get('retry_after')))
            if candidate is None and not held(report):
                candidate,report,more=repair_quiz(before,self.store,
                    self.store.get_question_provider(qid),progress=progress,source_id=qid)
                failures.extend(more)
            if candidate is None and not held(report):
                candidate,report,replacement_failures=replace_in_topic(before,self.store,
                    self.store.get_question_provider(qid),progress=progress,source_id=qid)
                failures.extend(replacement_failures)
            if candidate is None:
                return {**initial,'repaired':False,'repair_issues':failures,
                        'blocked':(report or {}).get('blocked',initial.get('blocked',False)),
                        'retry_after':(report or {}).get('retry_after',initial.get('retry_after',0))}
            if report.get("replacement"):self.store.apply_topic_replacement(qid,before,candidate,report)
            else:self.store.apply_repair(qid,before,candidate,report)
            record_saved(self.store,qid,candidate,report)
            return {'id':qid,'status':'verified','repaired':True,'replaced':bool(report.get('replacement')),'dictionary_confirmed':4,
                    'changes':report['repair']['changes'],'issues':[],
                    'tier':report['tier']}

    def daily(self,day=None,count=6,providers=None):
        current=day or date.today();plan=daily_plan(current,self.store.topic_counts())
        if self.store.daily_exists(current.isoformat()):
            return {"skipped":True,"reason":"Day already generated","plan":plan}
        result=self.generate(plan["topic"],plan["level"],count,plan["format"],providers)
        if result["accepted"]:
            self.store.daily_record(current.isoformat(),plan["topic"],result)
        return {"plan":plan,**result}

    def output_folders(self):
        settings=self.production.settings()
        candidates=[settings["export_dir"],*settings.get("export_history",[]),
                    str(self.root/"videos")]
        return list(dict.fromkeys(Path(p).resolve() for p in candidates))

    def video_path(self,name):
        if isinstance(name,str) and Path(name).is_absolute():
            path=Path(name).resolve()
            if path.parent in self.output_folders() and path.suffix.lower()==".mp4" and path.is_file():return path
            raise ValueError("Video không thuộc thư mục xuất của Studio.")
        if not isinstance(name,str) or Path(name).name!=name or not name.endswith(".mp4"):
            raise ValueError("Tên video không hợp lệ.")
        folders=self.output_folders()
        candidates=[(directory/name).resolve() for directory in folders]
        matches=list(dict.fromkeys(p for p in candidates if p.parent in folders and p.is_file()))
        if len(matches)>1:
            raise ValueError("Có nhiều video trùng tên; chọn đường dẫn đầy đủ trong danh sách xuất.")
        if matches:return matches[0]
        raise ValueError("Không tìm thấy MP4.")

    def list_videos(self,limit=80):
        registry={str(Path(r["path"]).resolve()):r for r in self.store.list_videos(limit=1000)}
        with self.store.db() as c:
            reserved={r['output_name'] for r in c.execute("SELECT output_name FROM production_tasks WHERE status!='completed'")}
        found={}
        for folder in self.output_folders():
            if folder.is_dir():
                for file in folder.glob("*.mp4"):
                    if file.name in reserved and str(file.resolve()) not in registry:continue
                    try:
                        resolved=file.resolve()
                        if resolved.parent!=folder or not file.is_file():continue
                        found[str(resolved)]=(file,file.stat())
                    except OSError:continue
        sorted_files=sorted(found.values(),key=lambda pair:pair[1].st_mtime,reverse=True)
        output=[]
        for file,stat in sorted_files[:limit]:
            item=registry.get(str(file.resolve())) or {}
            from .thumbnails import thumbnail_path
            thumb=thumbnail_path(file)
            output.append({"name":file.name,"path":str(file.resolve()),
                "size_mb":round(stat.st_size/1048576,1),
                "status":item.get("status","legacy"),"seo_title":item.get("seo_title",""),
                "seo_caption":item.get("seo_caption",""),"topic":item.get("topic",""),
                "thumbnail_available":thumb.is_file(),
                "thumbnail_name":thumb.name if thumb.is_file() else ""})
        return output

    def thumbnail_for_video(self,name):
        from .thumbnails import thumbnail_path
        video=self.video_path(name)
        thumb=thumbnail_path(video)
        if not thumb.is_file():
            raise ValueError("Thumbnail chưa được tạo cho MP4 này")
        return thumb

    @media_operation
    def generate_legacy_thumbnails(self,limit=20,theme="hanji"):
        from .thumbnails import ensure_thumbnail,thumbnail_path
        if not 1<=int(limit)<=20:raise ValueError("Tối đa 20 video")
        registry={str(Path(row["path"]).resolve()):row
                  for row in self.store.list_videos(limit=1000)}
        results={"made":[],"existing":[],"errors":[]}
        for video in self.list_videos(limit=limit):
            name=video["name"]
            path=Path(video["path"])
            if thumbnail_path(path).is_file():
                results["existing"].append(name);continue
            info=registry.get(str(path.resolve()),{})
            try:
                records=json.loads(info.get("question_ids","[]"))
                questions=self.store.get_questions(records) if records else []
                level=questions[0].level if questions else "TOPIK"
                thumbnail=ensure_thumbnail(path,video.get("topic") or "Bài học tiếng Hàn",
                                  level,theme,self.production.settings(),self.production.logo())
                results["made"].append(thumbnail.name)
            except Exception as exc:
                results["errors"].append({"video":name,"reason":type(exc).__name__})
        return results

    def require_dictionary_qa(self,ids):
        from .qa_policy import certified
        questions=self.store.get_questions(ids)
        for qid,quiz in zip(ids,questions):
            if not certified(quiz,self.store.get_question_qa(qid)['report']):
                raise ValueError("Cần kiểm chứng cuối cùng bằng KRDict v6 cho cả bốn đáp án trước khi duyệt/xuất. Bấm Kiểm chứng & thay từ KRDict.")
        return questions

    def approve_questions(self,ids,status="approved"):
        if status=="approved":self.require_dictionary_qa(ids)
        return self.store.approve(ids,status=status)

    @media_operation
    def render_approved(self,ids,theme="hanji",filename=None,width=None,
                        with_voice=False,voice_engine="auto",progress=None):
        questions=self.store.get_questions(ids,status=("approved","auto_approved"))
        if not questions:raise ValueError("Chọn ít nhất một câu đã duyệt.")
        task=_PRODUCTION.get() or {}
        audit={**current_subject(),'source':'KRDict',
               'run_id':task.get('run_id',current_subject().get('run_id','')),'task_id':task.get('id',''),
               'question_ids':ids,'total':len(ids)}
        try:
            self.require_dictionary_qa(ids)
        except ValueError:
            self.store.append_qa_event({**audit,'kind':'render_blocked','passed':False,
                                        'reason':'qa_missing_or_stale'})
            raise
        config=self.production.settings()
        task=_PRODUCTION.get()
        if task:
            name=task['output_name']
        elif filename:
            name=filename
        else:
            topics={q.topic for q in questions}
            levels={q.level for q in questions}
            label=next(iter(topics)) if len(topics)==1 else "Tổng hợp tiếng Hàn"
            level=next(iter(levels)) if len(levels)==1 else "TOPIK MIX"
            name=video_name(self.store.allocate_video_number(),label,level,
                            width or config["width"])
        if Path(name).name!=name or not name.endswith(".mp4"):
            raise ValueError("Tên file xuất không hợp lệ.")
        path=Path(config["export_dir"])/name
        if path.exists():raise ValueError("Tên file đã tồn tại.")
        topic_label=questions[0].topic if len({q.topic for q in questions})==1 else "Tổng hợp"
        level_label=questions[0].level if len({q.level for q in questions})==1 else "TOPIK MIX"
        tags=self._branding_for_video(topic_label,level_label)
        manifest=[]
        for qid,quiz in zip(ids,questions):
            qa=self.store.get_question_qa(qid);report=qa['report']
            manifest.append({'question_id':qid,'clue':quiz.short_clue,'content_digest':content_digest(quiz),
                             'audit_id':report.get('audit_id',''),'reviewed_at':qa['reviewed_at'],
                             'qa_version':report.get('version'),'final_validator':report.get('final_validator'),
                             'evidence':{word:{field:entry.get(field) for field in
                                ('headword_codes','translations','match_to_clue','match_to_displayed_meaning','cache_hit','fetched_at')}
                                 for word,entry in report.get('dictionary',{}).items()}})
        audit={**audit,'video':name,'manifest':manifest}
        self.store.save_memory_backup()
        self.store.append_qa_event({**audit,'kind':'render_gate_passed','passed':True})
        try:
            completed=render(
                questions,path,theme=theme,width=width or config["width"],
                fps=config["fps"],think=config["think"],reveal=config["reveal"],
                with_voice=with_voice,voice_cache=config["cache_dir"],
                voice_engine=voice_engine,transition=config["transition"],
                intro=config["intro"],sfx=config["sfx"],sfx_volume=config["sfx_volume"],
                logo_path=self.production.logo(),logo_position=config["logo_position"],
                logo_scale=config["logo_scale"],logo_x=config["logo_x"],logo_y=config["logo_y"],
                progress=progress,shorts_safe=config.get("shorts_safe",True),metadata=tags)
            from .metadata import verify_metadata
            verify_metadata(completed,tags)
            self.store.mark_rendered(ids,completed,expected=questions)
        except Exception as exc:
            # Failed metadata, stale content or a late encoder callback must
            # never expose an unregistered MP4 as a finished legacy video.
            path.unlink(missing_ok=True)
            self.store.append_qa_event({**audit,'kind':'render_failed','passed':False,'reason':type(exc).__name__})
            raise
        self.store.append_qa_event({**audit,'kind':'render_completed','passed':True})
        try:
            from .thumbnails import ensure_thumbnail
            actual_cfg={**config,"width":width or config["width"]}
            ensure_thumbnail(completed,topic_label,level_label,theme,
                             actual_cfg,self.production.logo())
        except Exception as exc:
            self.store.log("thumbnail_error",type(exc).__name__)
        return completed

    def preview(self,question_id,theme="hanji",reveal_answer=True,show_logo=True):
        from PIL import Image
        if theme not in ("hanji","blue","sejong"):raise ValueError("Mẫu giao diện không hợp lệ.")
        q=self.store.get_questions([question_id])[0]
        config=self.production.settings()
        elapsed=1.35+config["think"]+.6 if reveal_answer else 1.35+config["think"]-.5
        im=draw_frame(q,1,1,theme,elapsed,config["think"],540,
            config["reveal"],config["transition"],
            self.production.logo() if show_logo else None,
            config["logo_position"],config["logo_scale"],
            logo_x=config["logo_x"],logo_y=config["logo_y"],
            shorts_safe=config.get("shorts_safe",True))
        buf=io.BytesIO()
        im.save(buf,format="PNG")
        return buf.getvalue()

    @media_operation
    def preview_motion(self,question_id,theme="hanji",with_voice=False,voice_engine="auto"):
        questions=self.store.get_questions([question_id])
        cfg=self.production.settings()
        folder=Path(cfg["cache_dir"])/"video_previews"
        folder.mkdir(parents=True,exist_ok=True)
        path=folder/("preview_"+uuid.uuid4().hex[:12]+".mp4")
        render(questions,path,theme=theme,width=540,fps=cfg["fps"],
               think=cfg["think"],reveal=cfg["reveal"],
               intro=cfg["intro"],transition=cfg["transition"],sfx=cfg["sfx"],
               sfx_volume=cfg["sfx_volume"],with_voice=with_voice,
               voice_engine=voice_engine,voice_cache=cfg["cache_dir"],
               logo_path=self.production.logo(),logo_position=cfg["logo_position"],
               logo_scale=cfg["logo_scale"],logo_x=cfg["logo_x"],logo_y=cfg["logo_y"],
               shorts_safe=cfg.get("shorts_safe",True))
        for old in sorted(folder.glob("preview_*.mp4"),
                          key=lambda x:x.stat().st_mtime,reverse=True)[20:]:
            old.unlink(missing_ok=True)
        return path

    def preview_clip_path(self,name):
        if not name.startswith("preview_") or not name.endswith(".mp4") or Path(name).name!=name:
            raise ValueError("Preview file không hợp lệ.")
        folder=Path(self.production.settings()["cache_dir"])/"video_previews"
        path=(folder/name).resolve()
        if path.parent!=folder.resolve() or not path.is_file():
            raise ValueError("Preview đã hết hạn.")
        return path

    def render_many(self,ids,theme="hanji",per_video=6,with_voice=False,
                    voice_engine="auto"):
        if not isinstance(ids,list) or not 1<=len(ids)<=120 or len(set(ids))!=len(ids):
            raise ValueError("Chọn từ 1 đến 120 câu không trùng.")
        if not 1<=per_video<=6:
            raise ValueError("Chia từ 1 đến 6 câu cho mỗi video Reels.")
        self.store.get_questions(ids,status=("approved","auto_approved"))
        completed=[]
        for i in range(0,len(ids),per_video):
            try:
                output=self.render_approved(ids[i:i+per_video],theme=theme,
                                            with_voice=with_voice,voice_engine=voice_engine)
                completed.append(output)
            except Exception as exc:
                return {"videos":completed,"failed_at":i,
                        "error":safe_error(exc,500),"partial":True}
        return {"videos":completed,"partial":False}

    @media_operation
    def edit_answer_details(self,qid,fields):
        return self.store.update_answer_details(qid,fields)

    @media_operation
    def enrich_answer_details(self,ids):
        from .answer_enrichment import suggest, DETAIL_KEYS
        if not isinstance(ids,list) or not 1<=len(ids)<=6 or len(set(ids))!=len(ids):
            raise ValueError("Chọn tối đa 6 câu chưa xuất để bổ sung AI.")
        result=[]
        for qid in ids:
            # Only unrendered questions can be edited.
            quiz=self.store.get_questions([qid])[0]
            improved,provider=suggest(quiz)
            changes={k:getattr(improved,k) for k in DETAIL_KEYS}
            outcome=self.store.update_answer_details(qid,changes,expected=quiz)
            result.append({"id":qid,"provider":provider,"missing":outcome["missing"]})
        return {"updated":result,"requires_review":True}

    def _branding_for_video(self,topic="",level=""):
        """Build source-specific metadata without requiring manual form input."""
        from datetime import datetime,timezone,timedelta
        cfg=dict(self.production.settings())
        if cfg.get("auto_metadata",True):
            year=datetime.now(timezone(timedelta(hours=7))).year
            label=str(topic or "Bài học tiếng Hàn").strip()
            suffix=(" | "+str(level).strip()) if level else ""
            cfg.update({
                "metadata_title":("Tiếng Hàn So Easy | "+label+suffix)[:200],
                "metadata_artist":"Tiếng Hàn So Easy",
                "metadata_copyright":"© "+str(year)+" Tiếng Hàn So Easy · tienghansoeasy.io.vn",
                "metadata_comment":"Giáo dục tiếng Hàn · tienghansoeasy.io.vn",
            })
        return cfg

    def inspect_video_metadata(self,name):
        from .metadata import inspect_metadata
        return inspect_metadata(self.video_path(name))

    @media_operation
    def repair_legacy_video_metadata(self,limit=20):
        """One-click repair for older outputs; skip scheduled videos."""
        from .metadata import inspect_metadata,overwrite_metadata
        if not isinstance(limit,int) or not 1<=limit<=20:
            raise ValueError("Cho phép tối đa 20 video mỗi lượt.")
        result={"checked":0,"repaired":[],"already_compatible":[],
                "skipped":[],"errors":[]}
        for item in self.list_videos(limit=limit):
            name=item["name"]
            try:
                path=self.video_path(name)
                if self.store.has_pending_page_job(path) or self.store.has_outbound(path):
                    result["skipped"].append({"video":name,"reason":"Đang có lịch đăng"})
                    continue
                before=inspect_metadata(path)
                result["checked"]+=1
                if before["verified"] and before["layout"]=="ilst":
                    result["already_compatible"].append(name)
                    continue
                tags=self._branding_for_video(item.get("topic",""))
                overwrite_metadata(path,tags)
                result["repaired"].append(name)
            except Exception as exc:
                result["errors"].append({"video":name,"reason":safe_error(exc,180)})
        return result

    @media_operation
    def overwrite_video_metadata(self,name):
        from .metadata import overwrite_metadata
        path=self.video_path(name)
        if self.store.has_pending_page_job(path) or self.store.has_outbound(path):
            raise ValueError("Video đang lên lịch hoặc chưa xác nhận trạng thái đăng Meta. Không ghi đè.")
        record=next((item for item in self.list_videos(limit=1000)
                     if item["name"]==name),{})
        return overwrite_metadata(path,self._branding_for_video(record.get("topic","")))

    def cache_stats(self):
        from .cache_manager import CacheManager
        media=CacheManager(self.production.settings()["cache_dir"]).stats()
        samples=CacheManager(self.root/"tts_samples").stats()
        return {"files":media["files"]+samples["files"],
                "bytes":media["bytes"]+samples["bytes"],
                "mb":round((media["bytes"]+samples["bytes"])/1048576,2),
                "media":media,"voice_samples":samples}

    @media_operation
    def clear_cache(self,days=0):
        self.store.save_memory_backup()
        if not isinstance(days,int):raise ValueError("Invalid retention setting")
        media=CacheManager(self.production.settings()["cache_dir"]).clear(
            older_than_days=days,dry_run=False)
        samples=CacheManager(self.root/"tts_samples").clear(
            older_than_days=days,dry_run=False)
        return {"deleted":media["files"]+samples["files"],
                "freed_mb":round((media["bytes"]+samples["bytes"])/1048576,2),
                "errors":media["errors"]+samples["errors"],
                "remaining":self.cache_stats()}

    @media_operation
    def test_voice(self,language,engine):
        from .voice import test_speech
        return test_speech(language,engine,self.root/"tts_samples")

    @media_operation
    def set_logo(self,content):
        return self.production.set_logo(content)

    def auto_seo_for_video(self,path):
        """Generate optional AI metadata; never lose rendered MP4 if the AI fails."""
        item=self.store.get_video(path)
        try:
            result=self.seo_video(Path(path).name)
            return {"source":"AI","title":result["title"],"caption":result["caption"]}
        except Exception:
            topic=item["topic"] or "Từ vựng tiếng Hàn"
            title=("Học tiếng Hàn | "+topic+" | TOPIK Quiz")[:100]
            caption=("Bạn biết những từ tiếng Hàn về "+topic+
                     " chưa? Cùng luyện tập với Tiếng Hàn So Easy! "+
                     "#TiengHanSoEasy #HocTiengHan #TOPIK #Shorts")
            self.store.set_video_seo(path,title,caption)
            return {"source":"template","title":title,"caption":caption}

    def schedule_platform(self,name,platform,title,caption,when,
                          public_url="",privacy="private"):
        return self.schedule_platforms(name,[platform],title,caption,when,public_url,privacy)[platform]

    def schedule_platforms(self,name,platforms,title,caption,when,public_url="",privacy="private"):
        from .instagram import InstagramAccount,validate_public_url
        from .youtube import YouTubeAccount
        if not isinstance(platforms,list) or any(not isinstance(p,str) for p in platforms):
            raise ValueError("Danh sách nền tảng không hợp lệ.")
        path=self.video_path(name)
        if "facebook" in platforms and not all(credentials(self.root/"facebook.local.json")):
            raise ValueError("Chưa kết nối Facebook Page.")
        if "instagram" in platforms:
            validate_public_url(public_url)
            if not InstagramAccount(self.root).status()["connected"]:
                raise ValueError("Chưa kết nối Instagram Professional.")
        if "youtube" in platforms and not YouTubeAccount(self.root).status()["connected"]:
            raise ValueError("YouTube chưa được kết nối bằng OAuth.")
        from .publishing_accounts import account_key
        targets={p:account_key(self.root,p) for p in platforms}
        return self.store.schedule_outbound_batch(path,platforms,title,caption,when,public_url,privacy,targets=targets)

    def seo_video(self,name):
        from .seo import draft
        path=self.video_path(name)
        item=self.store.get_video(path)
        ids=json.loads(item["question_ids"])
        result=draft(self.store.get_questions(ids))
        self.store.set_video_seo(path,result["title"],result["caption"])
        return result

    def schedule(self,video_path,caption,at,title=""):
        target=Path(video_path).resolve()
        folders=self.output_folders()
        if target.parent not in folders or not target.is_file() or target.suffix.lower()!=".mp4":
            raise ValueError("Video không thuộc thư mục xuất của Studio.")
        page,token=credentials(self.root/"facebook.local.json")
        if not page or not token:
            raise ValueError("Chưa kết nối Facebook Page. Vào tab Lịch đăng Page.")
        if len(title)>160 or len(caption)>2000:
            raise ValueError("Tiêu đề hoặc mô tả quá dài.")
        from .publishing_accounts import account_key
        job_id=self.store.add_job(target,caption,at,title,target_key=account_key(self.root,"facebook"))
        try:self.store.mark_scheduled(target)
        except ValueError:pass  # Legacy video, already tracked in jobs.
        return job_id
