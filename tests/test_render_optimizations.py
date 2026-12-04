import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from studio.quiz import Quiz
from studio.renderer import draw_frame,shorts_safe_frame,render
from studio.voice import prepare_events,synthesize


class RenderOptimizationTests(unittest.TestCase):
    def quiz(self):
        return Quiz(topic='Test',question='Nước',correct='물',wrong1='차',wrong2='집',wrong3='책')

    def test_static_layers_are_reused_across_countdown_and_fades(self):
        for safe in (False,True):
            layers={}
            with patch('studio.renderer.shorts_safe_frame',wraps=shorts_safe_frame) as resize:
                frames=[draw_frame(self.quiz(),1,1,'hanji',elapsed,think=4,reveal=1.5,
                                   shorts_safe=safe,_layers=layers)
                        for elapsed in (.1,.6,1.35,2,3,5.35,6,7)]
                self.assertEqual(resize.call_count,2 if safe else 0)
            for elapsed,frame in zip((.1,.6,1.35,2,3,5.35,6,7),frames):
                self.assertEqual(frame.tobytes(),draw_frame(self.quiz(),1,1,'hanji',elapsed,
                                  think=4,reveal=1.5,shorts_safe=safe).tobytes())
            self.assertNotEqual(frames[3].tobytes(),frames[4].tobytes())

    def test_tts_downloads_overlap_and_timeline_remains_in_question_order(self):
        barrier=threading.Barrier(4)
        with tempfile.TemporaryDirectory() as folder:
            def download(text,voice,*args):
                barrier.wait(timeout=3)
                return Path(folder)/('vi.mp3' if text=='Nước' else 'ko.mp3')
            with patch('studio.voice.synthesize',side_effect=download), \
                    patch('studio.voice.audio_duration',return_value=1):
                events,scenes=prepare_events([self.quiz(),self.quiz()],folder,4,1.5,
                                             intro=.5,transition=.3,return_scenes=True)
            self.assertEqual([event[0].name for event in events],['vi.mp3','ko.mp3']*2)
            self.assertEqual(len(scenes),2)
            self.assertLess(events[1][1],events[2][1])

    def test_concurrent_identical_tts_requests_have_unique_staging_files(self):
        from concurrent.futures import ThreadPoolExecutor
        from studio.voice import VI_VOICE
        barrier=threading.Barrier(2)
        names=[]
        with tempfile.TemporaryDirectory() as folder:
            def save(text,language,path):
                names.append(path.name)
                path.write_bytes(b'a'*200)
                barrier.wait(timeout=3)
            with patch('studio.voice.readiness',return_value={'google':True}), \
                    patch('studio.voice._speak_google',side_effect=save), \
                    ThreadPoolExecutor(max_workers=2) as pool:
                results=list(pool.map(lambda _:synthesize('Nước',VI_VOICE,folder,'google'),range(2)))
            self.assertEqual(len(set(names)),2)
            self.assertEqual(results[0],results[1])
            self.assertEqual(list(Path(folder).glob('*.working.mp3')),[])

    def test_metadata_is_written_during_mux_and_verified(self):
        from studio.metadata import inspect_metadata
        fields={'metadata_title':'Nước','metadata_artist':'Studio',
                'metadata_copyright':'Studio','metadata_comment':'Test'}
        with tempfile.TemporaryDirectory() as folder:
            output=Path(folder)/'render.mp4'
            with patch('studio.metadata.overwrite_metadata') as rewrite:
                render([self.quiz()],output,think=4,reveal=1.5,transition=.3,intro=.5,
                       sfx=False,metadata=fields)
            rewrite.assert_not_called()
            tags=inspect_metadata(output)
            self.assertTrue(tags['verified'])
            self.assertEqual(tags['tags']['title'],'Nước')
