# 🇰🇷 Tiếng Hàn So Easy Video Studio

AI video quiz automation for Vietnamese learners of Korean, branded for https://tienghansoeasy.io.vn/.

**Status: MVP, requires production Facebook/API validation.** The GitHub repository is intentionally developed on a feature branch for review. This is not a cloud service.

## Features

- Free-tier-capable AI providers: Gemini, Groq, OpenRouter. Optional local Ollama.
- Provider fallback without bypassing quotas or rate limits.
- SQLite history with normalized hashes, exact and approximate duplicate checks.
- More than 50 topic families, day-by-day topic rotation and TOPIK levels.
- Draft -> human review -> approved -> render -> schedule -> publish.
- Vertical Korean quiz videos: Hanji, Blue Modern and Sejong templates.
- Facebook Page Reels publication using official Meta Graph API stages.
- Local dashboard at 127.0.0.1:8765 and Python CLI.

## Install (Windows or Linux)

Prerequisites: Python 3.10+, FFmpeg on PATH.

    python -m pip install -r requirements.txt
    python main.py serve

Open http://127.0.0.1:8765 in your browser. This unauthenticated local UI must **never** be exposed to a public network.

## API credentials

View .env.example for supported environment variables. The app reads OS environment variables. It does NOT automatically load the .env file.

PowerShell example:

    $env:GEMINI_API_KEY="your_own_key"
    $env:GROQ_API_KEY="your_own_key"
    $env:OPENROUTER_API_KEY="your_own_key"
    python main.py serve

Provider order: Gemini, Groq, OpenRouter, then local Ollama (opt-in ENABLE_OLLAMA=1). Default model IDs are examples and availability can change. Free tier limits depend on provider and account. Never commit real API keys or attempt quota circumvention.

## CLI workflow

Generate six drafts:

    python main.py generate --topic "Giao tiếp" --level "TOPIK 1" --count 6

Create one daily batch (drafts only):

    python main.py daily --count 6

View and approve after checking grammar, ambiguity and answers:

    python main.py questions
    python main.py approve QUESTION_ID_1 QUESTION_ID_2

Render approved questions:

    python main.py render QUESTION_ID_1 QUESTION_ID_2 --theme hanji

Schedule a video with an explicit timezone:

    python main.py schedule --video "FULL_PATH_TO_DATA_VIDEOS_MP4" --caption "Học tiếng Hàn" --at "2026-12-01T18:00:00+07:00"

Keep ONE process running continuously to publish scheduled jobs:

    python main.py worker

Or run the dashboard, which includes a worker:

    python main.py serve

Do not run worker and dashboard concurrently against the same job database. Daily batch creation can be triggered with Windows Task Scheduler or cron. The system does not independently create daily batches when the app is shut down.

## Facebook Page

Requires your own FB_PAGE_ID and FB_PAGE_ACCESS_TOKEN (Page token), corresponding permissions and any Meta App Review approvals. Uses the Page Reels flow: initialize, upload MP4 to Meta's returned rupload.facebook.com URL, then finish with published state. The publish API has NOT been exercised against a real Page in this development environment. Meta may require updated API versions, video processing checks, permissions or parameters. Consult official Meta Graph API documentation before publishing.

When an upload request fails with an uncertain remote state the job becomes needs_review and **is not retried automatically**, to prevent duplicate posts. Even a successful finish response is not proof of a fully processed and publicly visible Reel. Confirm on your Page/Business Suite.

## Duplicate prevention and accuracy

SQLite retains both approved and rejected prompts. A SHA-256 fingerprint prevents exact normalized duplicates, and string similarity rejects near-duplicate questions. This will NOT prevent all semantic duplicates, and global answer uniqueness may over-restrict common beginner words. There is no mathematical guarantee of infinite non-repeating questions. Every AI question requires semantic review before export.

## Project map

- main.py: CLI entry point.
- studio/quiz.py: schema, validation, curriculum.
- studio/ai.py: multi-provider AI.
- studio/database.py: SQLite data and job states.
- studio/service.py: workflow orchestration.
- studio/renderer.py: Pillow + FFmpeg.
- studio/webapp.py: localhost dashboard.
- studio/publisher.py: Facebook Page Reels.
- studio/scheduler.py: worker.
- tests/: standard library unit tests.

Run tests:

    python -m unittest discover -s tests -v

## Bộ nhớ câu hỏi local bền vững · audit 2026-11-15

Bản nâng cấp lưu sổ chống trùng riêng trong bảng `question_memory` của
`studio.sqlite3`. Sổ này chỉ thêm lịch sử: xóa bản nháp, dọn thùng rác, thử lại
video lỗi, sửa đáp án hoặc dọn cache không làm mất dấu câu cũ. Khi nâng cấp,
ứng dụng tự nhập câu hiện có, câu trong thùng rác và lịch sử sửa còn trong DB.
Câu đã bị xóa hoàn toàn trước nâng cấp chỉ có thể nhớ lại từ bản sao lưu.

Chặn câu/gợi ý trùng sau chuẩn hóa Unicode, dấu câu, chữ hoa/thường và ký tự ẩn;
chặn đáp án đúng tiếng Hàn đã dùng, kể cả khác khoảng trắng. Có kiểm tra gần
trùng trên toàn sổ, không chỉ 50 câu gần nhất. Đáp án nhiễu có thể được dùng lại.
Sổ chống trùng không chứng minh được mọi cách diễn đạt đồng nghĩa; không cam
kết có vô hạn câu mới. Hệ thống từ chối câu trùng thay vì hạ tiêu chuẩn để đủ số.

Trong **Thiết lập / Dọn bộ nhớ**, xem số câu đã nhớ, tải bản sao lưu JSONL
và gộp bản sao lưu (tối đa 8 MB qua dashboard). Gộp không xóa lịch sử hiện có
và không tạo lại bản nháp. File lớn hơn có thể gộp bằng CLI:

```bash
python main.py --data data memory status
python main.py --data data memory export /path/to/question-memory.jsonl
python main.py --data data memory import /path/to/question-memory.jsonl
```

Đóng ứng dụng trước khi sao lưu toàn bộ thư mục dữ liệu. Bản Windows lưu tại
`%LOCALAPPDATA%\TiengHanSoEasyStudio`; bản mã nguồn dùng `--data` (mặc định
`data/`). Giữ `studio.sqlite3` hoặc bản sao lưu bộ nhớ khi đổi máy/cài lại.
Nếu xóa/mất DB và mọi bản sao lưu, lịch sử không thể tự phục hồi.
JSONL chỉ chứa nội dung chống trùng; không chứa API keys hay token.

QA v4 kiểm tra nghĩa hiển thị của cả bốn lựa chọn. Các câu chỉ được máy duyệt
theo QA cũ trở về bản nháp một lần để kiểm chứng lại; câu người dùng đã duyệt
và video đã xuất được giữ nguyên. Xem [báo cáo audit](AUDIT_LOCAL_MEMORY.md).

## Known MVP limitations

- Online Vietnamese and Korean voice synthesis via edge-tts is available when selecting Voice; music is not included.
- No cloud hosting or unattended publishing when laptop/server is off.
- No production OAuth consent, token renewal, permission verification, or Meta publish status polling.
- No rigorous semantic validation: human editorial review is mandatory.
- No embeddings-based dedupe at high volume.
- The renderer uses a 540x960 base canvas and upscales for larger resolutions; native 1080p typography is a future improvement.
- Daily batch needs external cron/Windows Task Scheduler trigger.

## Windows one-click EXE (v0.4.0)

A Windows GitHub Actions workflow creates a standalone desktop EXE containing Python runtime, Pillow, edge-tts, FFmpeg and FFprobe. Download from the repository Releases (or the Build Windows EXE Actions artifact if release publishing is restricted). Double-click TiengHanSoEasyStudio.exe to start the local dashboard. Data is stored in the user's LOCALAPPDATA/TiengHanSoEasyStudio directory. The EXE does not require installing Python or FFmpeg separately.

## Multiple API keys

The local dashboard has a key pool section. Enter multiple keys separated by commas for Gemini, Groq or OpenRouter, and save. Keys are stored in a LOCAL keys.local.json file, excluded from Git. Windows encrypts the file with DPAPI for the current user; non-Windows files use owner-only permissions. Do not expose the dashboard publicly. Alternatively configure GEMINI_API_KEYS, GROQ_API_KEYS, OPENROUTER_API_KEYS or the single-key env vars. Requests rotate keys round-robin within a provider. HTTP 429 cools down only the affected credential and tries the next ready key once. Retry-After and Gemini RetryInfo are respected. If every key is limited, production waits until the earliest key is ready. Keys in the same Gemini project may share quota, so additional keys do not necessarily increase capacity. Provider fallback remains available.

## Vietnamese and Korean voice

The dashboard now enables narration by default (checkbox). It requests online Vietnamese speech for each question and Korean speech for the correct answer, caches generated MP3 clips, and mixes them into the MP4 with FFmpeg. Audio output must pass an FFprobe stream check. If speech synthesis is unavailable the program raises an error rather than silently producing a mute MP4. The CLI can explicitly request voice with the --voice flag. edge-tts requires Internet and its availability/service conditions can change.

### Validation status

- Offline FFmpeg audio mux is covered by automated tests using generated tone audio without network.
- Online edge-tts and the actual Meta API require separate tests with Internet and user credentials.
- Windows EXE build is performed and published by GitHub Actions on the main branch.

## Windows GUI hotfix (v0.2.1)

Fixes Brave/Chrome ERR_EMPTY_RESPONSE when running the frozen no-console EXE. Python's default HTTP request logger tries to write to sys.stderr, which is None in PyInstaller --windowed. The HTTP handler now sends request and crash logs through the file logger instead. The GUI waits for the health endpoint before opening the browser and shows a usable startup error. Logs: LOCALAPPDATA/TiengHanSoEasyStudio/studio.log. GitHub Actions now launches the actual built EXE in --smoke-server mode and verifies /health, / and /api/status before releasing it.

If you previously downloaded v0.2.0, close it and use v0.2.1 instead. The existing local database and saved API keys stay in LOCALAPPDATA/TiengHanSoEasyStudio.

## v0.3.0: TXT keys and random-topic dashboard

The dashboard now has four tabs (Create / Review & Render / API Keys TXT / Facebook Page). You no longer type a topic. On opening, the app selects a random subject from the curriculum. Click **Đổi chủ đề khác** to reroll without immediately repeating the current subject; selection favors less-used topics. Then click **Tạo câu hỏi chủ đề này**, review draft questions, approve them, and export MP4. The app prevents rendering when no approved questions are selected rather than displaying an unhelpful error. Use the **Chọn câu đã duyệt** button for convenience.

### Import API keys from TXT

In **API Key TXT**, choose Gemini, Groq or OpenRouter as the default service, select a .txt file (up to 64 KB), and click **Nhập key từ TXT**. One key per line, comma-separated lines and comments (lines beginning # or //) are supported. A combined file can contain sections:

    [gemini]
    YOUR_GEMINI_KEY_1
    YOUR_GEMINI_KEY_2
    [groq]
    YOUR_GROQ_KEY
    [openrouter]
    YOUR_OPENROUTER_KEY

Or use lines with provider names (e.g. gemini: MY_KEY). Imported keys are appended to the saved local pool with duplicates skipped, preserving previously saved keys. TXT is read in your browser; the content is sent only to the local server on 127.0.0.1 and is stored as plaintext in LOCALAPPDATA/TiengHanSoEasyStudio/keys.local.json. Delete the original TXT yourself after import if you do not need it. Never commit keys or expose the local dashboard to the Internet.

The publishing section now shows generated MP4 files in a dropdown rather than requiring you to type their full paths. Voice still depends on a working internet connection and the online TTS service. Meta Page publishing still needs a valid Page token and real-world verification.

This version is built by the Windows EXE workflow, which checks the actual bundled UI and the random-topic API before creating the v0.3.0 GitHub Release.

## v0.3.1: Choose and test AI models

The Studio UI in **API & Model** now supports a separate chosen model for Gemini,
Groq, and OpenRouter. Click **Lấy danh sách model từ API** to fetch models available
to your connected key directly from the provider; select one, optionally test it
using **Thử model với API key**, then click **Lưu model đang chọn**.
You can choose a key number in the pool for testing without revealing the key.
The service checks your configured model on every generation request and persists
the choice in the local data folder as models.local.json. No API keys are returned
by the model endpoints.

- GET /api/models?provider=gemini|groq|openrouter: fetch list for an owned key.
- POST /api/models/select: persist {provider, model}.
- POST /api/models/test: submit {provider, model, key_position} to verify one model/key.
- GET /api/status: expose the selected **model IDs**, never actual API keys.

Gemini 2.5 Flash-Lite may return HTTP 404 for some newly created projects even
with a valid key. Use list models to see models accessible to your key. The model
list can include paid-only models; neither listing nor successful testing proves
a free tier. Model test makes a real short API generation request and consumes
some tokens. HTTP 429 puts the affected key on cooldown; model discovery can
try other ready keys. An explicit model/key test always uses the selected key. Each key may have different model entitlements, so test the
keys you intend to use before producing large batches.

v0.3.1 EXE is built by Windows GitHub Actions and smoke-tests that the bundled
UI contains the model selector and that /api/status reports model configuration.
Older local API keys and question databases are preserved on update.

## v0.3.2: TTS fails with NoAudioReceived

Edge TTS occasionally returns `NoAudioReceived` even with healthy Internet. Studio
now retries Edge for each voice, tries an alternate Edge voice, and in the default
Auto mode falls back to gTTS (Vietnamese + Korean). Both Edge and gTTS are
unofficial online dependencies with independent limits and availability; no
internet service is guaranteed. Select **Tự động (Edge → Google)**, **Chỉ Edge**,
or **Chỉ Google**. Before rendering, click **Thử giọng tiếng Việt** and
**Thử giọng tiếng Hàn** to receive playable MP3 samples. These tests are real
third-party requests and need Internet. MP3 bytes are cached locally; no text
or API keys are committed. The render pipeline never silently declares an
audio failure a successful voiced video. If both TTS systems fail, switch off
voice explicitly to create a silent MP4 or investigate your network/service.

Settings for API models and keys remain unchanged. The Windows EXE contains
gTTS in addition to edge-tts, Pillow, FFmpeg and FFprobe.


## v0.4.0 · Production studio

- **Better type rendering:** Vietnamese is laid out with Windows Segoe UI and Korean with Malgun Gothic, explicitly separating font runs, Unicode NFC normalization, multi-line wrapping, and a readable minimum font size. The app uses installed OS fonts, not redistributable fonts. Linux preview requires suitable Noto Sans CJK and DejaVu fonts.
- **Slower, adjustable pacing:** defaults: opening 1.5s, countdown 5.5s, answer 2.8s, transition 0.8s. Video renders at 24 FPS for Facebook Reels. Each question has a soft fade/slide.
- **Consistent speech loudness:** FFmpeg loudnorm is applied to each TTS audio clip, with a peak limiter on the final mix. Original clock ticks, answer chime and transition swooshes are synthesized offline; no sound packs to download. SFX can be disabled and its gain adjusted.
- **Preview:** preview the exact quiz frame before/after answer, plus generate a short motion/SFX MP4 for one question before rendering a batch.
- **Branding:** import PNG/JPEG/WebP logo under 2 MB and adjust scale and corner placement; preview and final export share the same compositor.
- **Storage:** choose custom output and TTS cache folders with the local Windows folder picker. The app stores paths in \`production.local.json\` in your local user-data directory. Existing files are not deleted when changing folders.
- **Batch history:** new SQLite migration adds batch IDs, an exported status, a video registry and SEO metadata, while keeping your old questions. Filter by batch, by draft/approved/rendered/rejected, and paginate 20 questions per page.
- **Bulk publishing workflow:** render selected approved questions in groups of up to six per MP4. Successful groups are recorded even if a later group fails. New MP4 files appear in the media library.
- **Facebook Page connection:** paste your own Page ID and Page Access Token in the Facebook & SEO tab; Studio calls the official Graph API to verify that the Page is readable and stores the token with Windows DPAPI protection for the current Windows user. This is a **manual Page-token connection**, not automatic Facebook OAuth login. A successful read does NOT prove you have pages_manage_posts or Meta App Review approval; those can only be verified through authorized publishing. Never provide your token in chat or GitHub.
- **AI title/SEO drafts:** select a newly generated, registered MP4 and ask the configured AI provider to draft its Facebook title, description and hashtags based on the quiz questions. You must review/edit the text before scheduling. A draft is not silently published.
- **Scheduling:** the scheduler still requires the app to remain running. It uses Meta's Page Reels upload API, and keeps ambiguous network results in \`needs_review\`, with no automated repost. A successful upload response is not proof the Page has already surfaced the Reel.

**Availability:** Edge/gTTS, generative AI models and Meta publishing are internet-dependent, quota/permissions-dependent services. CI runs offline mocks and EXE smoke tests, not live Meta publishing or provider accounts. Always verify the Page, test a voice sample and preview one video before bulk publishing.

**Reels video length:** keep the total duration within your Page's supported Reels length by choosing around 3–6 questions per MP4. You can change timing and output resolution in the dashboard.

**Windows paths and saved secrets:** output/cache paths live only in local settings. API keys are still stored as plaintext in the local key file. Facebook token storage uses Windows per-user DPAPI and cannot be migrated to a different Windows user without reconnecting.



### Export-folder history and honest publishing states

Changing the output directory preserves your previous output directories in local
\`production.local.json\`. The media library can still find MP4s in previously
selected export folders and in the original Studio output folder. No existing MP4
files are moved or deleted.

The app avoids scheduling the same video twice while a scheduled, pending or
uncertain Meta job is already recorded. After Meta accepts the Reels finish call,
a job is marked \`submitted\` rather than publicly \`published\`. Confirm its
public appearance and moderation status on Meta Business Suite. Unexpected
upload failures are marked \`needs_review\` and never blindly retried.


## v0.4.1: Audio-first short quiz and romanized correct answers

- Newly AI-generated quiz items must include short Vietnamese \`clue\` (1–6 words),
  Hangul correct answer, its **Revised Romanization** \`romanization\`,
  and verified Vietnamese \`meaning\`. The full explanation is no longer read aloud.
- Existing 0.4.x SQLite questions are preserved. Common verbose prompts are
  shortened for on-screen display and speech without modifying the original
  question text in the database.
- **Narration before countdown:** actual Vietnamese TTS MP3 duration is measured
  with bundled FFprobe. The full countdown starts only after the clip completes,
  with a short pause. Countdown ticks and answer chime follow scene timestamps.
- Correct-answer screen shows highlighted Hangul, romanization and Vietnamese
  meaning. When a legacy quiz has no romanization, an approximate orthographic
  fallback is displayed with an explicit check-me note. This is NOT a fully
  accurate phonological pronunciation engine for irregular sound changes.
- The Korean TTS runs after the answer reveal. If the Korean clip takes
  longer than the configured reveal time, that scene extends automatically.
- Preview with voice enabled generates a one-question sample using actual online
  speech and the exact same audio-first timing as production MP4. Preview with
  voice disabled uses a short fixed prompt stage.
- The question bank displays short clue and the available meaning/romanization
  so reviewers can catch mistakes before approving.
- TTS requests still require Internet and provider availability. Model output
  is not a dictionary: people should verify translations and romanization
  before bulk publishing.



## v0.4.2: Four-choice pronunciation, MP4 copyright metadata, draggable logo, silent console and export progress

- Korean quiz questions now store **romanization + Vietnamese meaning for all four choices**:
  \`romanization\` / \`meaning\` for the correct answer, and
  \`wrong1_romanization\` / \`wrong1_meaning\` through \`wrong3_*\` for distractors.
  All choices show their individual reading and meaning **on reveal**, not before
  the countdown. The currently selected correct answer remains highlighted.
- AI-generated questions request all eight fields for the four answers.
  Older local questions remain readable unchanged. Use **AI bổ sung nghĩa/phiên âm**
  for up to six selected questions, review manually in **Sửa 4 đáp án**, and
  approve them again before exporting. Missing meanings are displayed as missing;
  the app will not invent translations from context.
- Video production settings now hold four metadata fields: title, artist, copyright
  statement and comment/website. New exports are tagged with FFmpeg stream copying
  (no extra video encoding), and **Ghi đè metadata** can re-tag an existing output
  safely after validating a temporary replacement. Scheduled videos are protected
  from accidental re-tagging where registered. **Metadata is not DRM, platform
  Content ID, proof of ownership or protection from downloading/re-encoding.**
- To position the logo, upload PNG/JPEG/WebP, open the static preview and drag the
  image anywhere in the video frame. X/Y are stored as normalized fractions of the
  available width/height for the scaled logo. Select a preset corner at any time
  or save the custom position. Final video and motion previews reuse this layout
  at both 540×960 and 1080×1920.
- **Export status:** /api/render/start creates a local single-worker job, and
  /api/render/progress?job_id=... reports phase and monotonically increasing
  percent. The dashboard polls and shows a progress bar, completed MP4 count,
  and any per-job error. Progress is based on pipeline stage and encoded frame
  count, not elapsed time, so it can advance unevenly. A job reaches 100% only
  after the MP4 file, its metadata and its registry entry have completed.
- On Windows every bundled FFmpeg and FFprobe child process in production
  runs using CREATE_NO_WINDOW. No extra black terminal windows should flash
  during export. The Studio window remains available, and one batch at a time
  avoids output-file contention.
- The previous synchronous /api/render and /api/render/batch endpoints remain
  for backwards compatibility. New UI uses the asynchronous endpoints.
- All API credentials remain in local user data. The new metadata/editor endpoints
  never send credentials to the browser. Existing locally saved question and
  video history is preserved.



## v1.0.0 Final Production Suite

**Báo cáo audit:** xem AUDIT_FINAL.md ngay tại thư mục gốc repository, gồm risk register, kiến trúc, release gates và giới hạn thực tế.

### Autopilot (không chọn từng câu)
- Mở mục **Sản xuất tự động**. Chọn 1–12 MP4/lượt, 1–6 câu/video, dải TOPIK, format, template, giọng đọc và profile.
- Engine chọn topic ít sử dụng và **không trùng topic trong cùng một lượt**, tạo câu mới qua AI, kiểm tra đủ nghĩa/phiên âm của A/B/C/D và chống trùng đáp án. Các câu đạt kiểm tra cấu trúc nhận trạng thái *auto_approved* riêng; nội dung chưa đủ nằm lại trong ngân hàng để duyệt. Machine check không chứng minh ngữ nghĩa tiếng Hàn đúng.
- Từng video xuất xong được ghi vào SQLite. Lượt sản xuất được ghi ở production_runs. Khi app khởi động lại sau crash, run chưa kết thúc được đánh dấu *interrupted*; video đã thành công không bị xóa.

### Video Shorts & Reels
- Mặc định đối với cấu hình mới: **1080×1920, 30 FPS**, H.264 yuv420p, AAC 48kHz. Cấu hình *Vùng an toàn Shorts/Reels* thu nhỏ vùng chữ để tránh các vùng overlay trên/dưới/bên phải.
- Logo kéo trên preview sử dụng cùng layout khi xuất MP4. Metadata title/artist/copyright/comment được gắn tự động trong bước render.
- Kể cả khi tắt TTS và SFX, video vẫn có một track AAC silent chuẩn thay vì không có audio.
- Tên MP4: THSE_YYYYMMDD_NNNNNN_topic_TOPIKn_1080x1920.mp4. Số thứ tự atomic trong SQLite, ngày theo giờ Việt Nam (+07:00).

### Cache
- Mục **Dọn cache & nhật ký** hiển thị tổng dung lượng của MP3 đã tạo, mẫu đọc và video preview. Có thể xóa toàn bộ hoặc chỉ những file cũ hơn 1/7/30 ngày.
- Chỉ xóa các file được đặt tên theo quy ước Studio. Không đụng tới database, MP4 đã xuất, logo, API keys hay thông tin Page. Không xóa khi một export đang chạy.

### Multi-platform publishing
| Nền tảng | Kết nối và xuất bản | Yêu cầu |
| --- | --- | --- |
| Facebook Page | Page Reels API như cũ | Page ID, Page Access Token, các quyền phù hợp |
| YouTube Shorts | OAuth Desktop client JSON, Google youtube.upload + youtube.readonly, resumable videos.insert | Google Cloud project & consent, quota; mặc định Private |
| Instagram Reels | Graph API Professional, xử lý container rồi media_publish | IG User ID/token và URL MP4 HTTPS công khai có thể tải từ Meta |
| TikTok | Sẵn MP4 và sao chép caption để đăng thủ công | Direct Post public yêu cầu audit và user consent; bản cá nhân không bypass |

Để thiết lập YouTube: tạo Google Cloud OAuth client kiểu Desktop, tải client JSON, nhập vào mục Đăng đa nền tảng, bấm kết nối và xác nhận trong trình duyệt. App lưu OAuth token bằng DPAPI trên Windows và chỉ yêu cầu quyền upload.

Instagram yêu cầu MP4 đã nằm trên URL HTTPS public (ví dụ ở CDN tự quản lý). Studio không tự host MP4 hoặc upload đến Instagram từ đường dẫn C:\\.

Lịch đăng trên từng nền tảng được lưu độc lập trong SQLite, chống đăng trùng MP4 cùng nền tảng. Các upload mạng có kết quả không chắc chắn nhận trạng thái *needs_review*, không tự đăng lại. Bạn phải giữ Studio/worker hoạt động khi tới giờ hẹn.

### Bảo mật và giới hạn
- Pool API keys cũ được migrate từ JSON plaintext sang DPAPI per-user Windows. Dữ liệu trên Linux sử dụng chmod 0600.
- Không lưu password Meta/Google trong app, không bỏ qua API app review/quota.
- **Metadata video không phải DRM hay chứng cứ pháp lý sở hữu.**
- Nếu chưa có kiểm chứng về dịch Hàn-Việt, hãy xem lại mẫu ngẫu nhiên trước khi đăng công khai hàng loạt.
- Các bài test CI dùng mock Google/Meta; việc upload thật vẫn phải kiểm thử với tài khoản cá nhân đã được cấp quyền.



## v1.1.0 · Template Hàn Quốc, Auto QA repair, Sự kiện

Đọc báo cáo audit nguyên nhân và cách sửa: [AUDIT_V110.md](AUDIT_V110.md).

### Video rõ nét, có họa tiết
- 540x960 / 1080x1920 giữ bố cục chính gần như toàn khung. Bỏ lỗi v1.0.0 co nội dung xuống 421x749 làm chữ nhỏ và không cân đối.
- Họa tiết chìm từ hình vector tự vẽ: mái cung điện Hàn Quốc, tháp N Seoul, hoa Mugunghwa, dải dancheong, nét giấy hanji. Mỗi template có sắc độ khác nhau, chữ và đáp án vẫn đứng trên lớp đồ họa.
- 30 FPS được giữ khi lưu cấu hình giao diện. Cần render một MP4 thử để xem trên điện thoại và kiểm tra các vùng overlay thực của mỗi nền tảng.

### Autopilot 0/N cần kiểm tra
- Không còn loại câu vì **cụm gợi ý không trùng nguyên văn nghĩa từ** (ví dụ “Giá rẻ nhưng” so với “nhưng”).
- Sinh thêm ứng viên câu hỏi, có vòng thử lại giới hạn, AI tự bổ sung nghĩa/phiên âm còn thiếu cho cả bốn đáp án trước khi quyết định đưa câu vào video.
- Nếu thiếu dữ liệu/AI hết quota, không tạo ra đáp án giả: giữ câu ở dạng nháp, hiển thị nhóm lý do. 0/N sẽ có trạng thái **Cần bổ sung câu hỏi**, không phải hoàn thành video thành công.
- Chỉ xác minh cấu trúc, **không thể thay thế kiểm tra độ chính xác tiếng Hàn**.

### Chủ đề theo sự kiện là mục riêng
- Autopilot thêm lựa chọn: **Chỉ ngẫu nhiên**, **Trộn 1 video sự kiện + phần còn lại ngẫu nhiên**, **Ưu tiên sự kiện**.
- Có bảng đề xuất sự kiện theo giờ Việt Nam trong vòng 45 ngày: 25/12 Noel/크리스마스, 1/1 năm mới, 1/3 삼일절, 5/5 어린이날, 15/8 광복절, 9/10 한글날, 11/11 Pepero.
- Các lễ âm lịch như Seollal/Chuseok cần nguồn niên lịch chính xác nên chưa tự gắn ngày.
- Không trộn sự kiện với random khi chưa chọn.

### Tự điền metadata và giao diện gọn
- Với MP4 mới, mặc định tự đặt **title theo chủ đề + cấp độ**, **artist: Tiếng Hàn So Easy**, **copyright: © năm hiện tại Tiếng Hàn So Easy**, **website: tienghansoeasy.io.vn**. Không phải điền tay hoặc bấm ghi đè sau khi render.
- Các tùy chọn sửa MP4 cũ được chuyển vào mục nâng cao, vì ghi đè video đã lên lịch có rủi ro.
- Nhóm xuất thủ công được thu gọn, không trộn với Autopilot. Bố cục form dùng CSS grid đáp ứng màn hình lớn/nhỏ.

Cách cập nhật: đóng Studio cũ; sao lưu thư mục LOCALAPPDATA/TiengHanSoEasyStudio, rồi mở EXE mới. Dữ liệu hỏi đáp và kho video cũ được giữ lại. Meta/YouTube/TikTok vẫn phải tuân thủ quyền API như báo cáo v1.0.0.


## v1.1.2: Sửa font Hàn và metadata Windows

Báo cáo nguyên nhân & kiểm chứng: [AUDIT_V112.md](AUDIT_V112.md).

- **Hangul rõ nét:** Studio rasterize chữ ngay tại độ phân giải xuất 1080×1920, không còn vẽ chữ 540p rồi phóng lớn. Căn baseline chung cho dòng trộn Hangul và chữ Việt, giữ bố cục Shorts và vị trí logo.
- **MP4 metadata tương thích rộng:** Ghi các thẻ ilst tiêu chuẩn (title, artist, copyright, comment, date, description, genre), không dùng use_metadata_tags / mdta. FFprobe kiểm tra được từng giá trị trước khi ghi đè file gốc.
- **Kiểm tra MP4 trực tiếp:** Ngân hàng & video → Metadata → chọn MP4 → Kiểm tra thẻ trong MP4. Màn hình hiển thị nội dung thật đọc từ file và loại thẻ.
- **Sửa video cũ:** Nút “Tự sửa metadata video cũ (tối đa 20)” sửa thẻ mdta/thiếu thẻ trong MP4 đã xuất trước đây, bỏ qua những video đang có lịch đăng. Nút cần xác nhận và đóng video trước khi thao tác.
- **Giới hạn Windows:** File Explorer → Properties → Details không luôn hiển thị Copyright/Author của MP4 kể cả khi thẻ chuẩn đã tồn tại. Hãy dùng công cụ kiểm tra metadata của Studio để xác minh. Metadata không phải DRM hoặc Content ID.
- **Lưu ý:** Sửa metadata chỉ đổi thẻ container, không làm video cũ nét hơn. Chỉ những video dựng lại ở v1.1.2 mới có chữ Hàn ở độ sắc nét mới.

Đóng bản cũ, sao lưu thư mục %LOCALAPPDATA%/TiengHanSoEasyStudio, rồi mở EXE cập nhật. Không cần nhập lại API keys.


## v1.2.0 · Final QA with KRDict + automatic topic thumbnails

**Technical audit:** [AUDIT_V120.md](AUDIT_V120.md).

### Why auto-generated questions looked “pending”
Questions are first written as drafts; previously only those rendered immediately
were auto-approved. The bank now separates **production status** from
**verification status**. Extra, unfinished or old questions display their
real QA evidence and reason. Questions that pass all automated gates become
`auto_approved` and remain ready if not yet rendered. Editing an answer
invalidates its prior AI approval.

### KRDict configuration
1. Get a key from the official Korean Basic Dictionary:
   https://krdict.korean.go.kr/vie/openApi/openApiInfo
2. In **API & Model**, select provider **KRDict**, import a TXT containing
   the key issued by KRDict (the app treats it as an opaque credential) (or use `[krdict]` section in a combined TXT), then
   click **Test KRDict**. The key is protected by user-local DPAPI on Windows.
3. In **Sản xuất tự động**, leave **strict** selected for KRDict Vietnamese
   dictionary evidence + a blind reverse-answering AI reviewer; switch to
   **assisted** if you knowingly accept AI-only checks on uncommon compounds.
4. In the bank, use **Kiểm chứng 8 câu AI mới** without ticking to review
   old drafts. Rejected/unknown questions remain available for editing.
5. Structural and two-direction AI checks reduce errors, not guarantee correctness.
   Sample-check videos before making a large batch public.

### Automatic thumbnails
- Every newly rendered MP4 automatically creates `<video>_thumbnail.jpg`
  from the same portrait intro artwork, with the actual topic and TOPIK level.
  JPG is kept beside the video, not in disposable cache.
- Use **Kho video** for JPG preview and individual download.
  For old MP4s, click **Tạo thumbnail cho MP4 cũ (tối đa 20)**.
- YouTube Shorts: After official OAuth upload, Studio waits for processing and
  calls Google's `thumbnails.set` in a **separate durable queue**. If the
  thumbnail fails, the MP4 is *not* re-uploaded.
- Facebook and Instagram: thumbnails are generated for preview/manual use.
  This version does **not** claim the Meta Reels APIs accepted a custom cover;
  platform behavior may select its own frame.
- Thumbnail setting requires the usual Google account permissions and may
  be refused despite successful MP4 upload.

Official references: https://krdict.korean.go.kr/vie/openApi/openApiInfo
and https://developers.google.com/youtube/data/reference/rest/v3/thumbnails/set .

### Safety
Back up `%LOCALAPPDATA%\TiengHanSoEasyStudio` before upgrading.
Old questions, videos, keys, logos, Page jobs and prior renders are retained.
Do not share dictionary/API keys in chat or GitHub.


## v1.2.1 hotfix · Autopilot stuck at 66% / slow API calls

Observed: a 3-video run displayed “AI tạo chủ đề 3/3” and 66% while only
1 MP4 + 1 JPG had been written. v1.2.0 used serial 100-second AI HTTP waits,
multiple QA reviewers and four KRDict lookups per candidate, while the
progress bar only updated between topics or FFmpeg frames. A long series of
timeouts could look like a freeze for over 30 minutes.

**Fixed:**
- Per-topic **cooperative 210-second QA budget**. AI network waits capped at
  20 seconds during Autopilot; KRDict waits capped at 6 seconds each.
  Only two configured AI fallback providers are attempted per generation
  step. Manual generation keeps its own less-restrictive settings.
- Progress now names the current topic, AI request, answer enrichment,
  KRDict + reverse AI validation, rendering and optional SEO drafting.
- Status polling reports elapsed runtime and time in current stage.
  Progress percentage represents work stages, **not elapsed time**.
- New **Dừng sau tác vụ hiện tại** button. Stopping while an MP4 is rendering
  waits for the current FFmpeg operation, then leaves completed MP4/JPG
  and the question bank intact. Closing the old stuck EXE may still be
  necessary; v1.2.0 has no cancellation endpoint.
- When a topic lacks enough verified questions before its QA budget,
  Autopilot records `needs_review` with a timeout reason, then continues
  to the next topic. It does not falsely claim all videos were created.
- Dictionary-strict verification skips redundant slow AI review when KRDict
  cannot match the correct word/sense or finds a potentially correct
  distractor. That candidate remains reviewable, not silently approved.

**Important:** A socket timeout is not a hard process kill for OS DNS,
thread hangs or a slow FFmpeg subprocess. The deadline is checked at
cooperative boundaries; it limits normal long-running API chains.
Start with **1 video / 3 questions** to validate your actual KRDict key,
selected AI model and Vietnamese TTS before a larger batch.

**Safe recovery from v1.2.0:**
1. Stop using the Start button; check the exported MP4/JPG and optionally
   preserve the `videos` folder.
2. Close Studio if the progress has not changed for an excessive period.
3. Back up `%LOCALAPPDATA%\\TiengHanSoEasyStudio`, especially
   `studio.sqlite3`, `keys.local.json`, `models.local.json`,
   `production.local.json` and `videos`.
4. Install the new EXE and verify the stored outputs in **Ngân hàng & video**.
5. Import/check KRDict key, select a working AI text model and test one
   small Autopilot run. Generated drafts and completed videos are preserved.

## v1.2.2 · KRDict Windows audit và sửa tích hợp

Báo cáo chi tiết: [AUDIT_V122.md](AUDIT_V122.md).

- Nhập key từ TXT UTF-8/UTF-16 Windows, nhận chuỗi key có dấu nháy bao ngoài;
  thêm tùy chọn **Thay bộ key** để đổi key KRDict cũ ở đầu bộ.
- Test KRDict gọi API trực tiếp, phân biệt thiếu key, lỗi API/mạng/TLS và thiếu nghĩa Việt.
- Không ghi đè kho key hỏng; giữ dấu tiếng Việt khi so nghĩa; strict QA yêu cầu bằng chứng
  cho cả đáp án nhiễu. Sửa xuất câu auto_approved và bảo vệ thao tác media/cache.
- YouTube cần kết nối OAuth lại để cấp thêm youtube.readonly cho kiểm tra xử lý video.
- Release EXE dùng tag theo build và đúng commit. Đóng EXE cũ trước khi mở bản mới.

Các kiểm thử offline không thay thế kiểm chứng với key KRDict thật trên máy Windows.

## v1.2.3 · Sửa QA bốn mùa bị nhận nhầm đồng nghĩa

Chi tiết: [AUDIT_V123.md](AUDIT_V123.md). KRDict tách bản dịch mục từ khỏi định nghĩa
mô tả để không coi mùa xuân/mùa thu đồng nghĩa với mùa đông chỉ vì định nghĩa có nhắc
tới mùa đông. Cache tự làm mới; sau khi mở EXE mới, kiểm chứng lại các câu đang cần QA.
Tên riêng Rudolph (`루돌프`) không thay thế từ chung “tuần lộc” (`순록`).

## v1.3.0 · KRDict + AI tự sửa câu lỗi

[Thiết kế và kiểm chứng](AUDIT_V130.md). Ngân hàng có **Tự sửa câu đã chọn**;
nút kiểm chứng cũ được nâng thành **Kiểm tra & tự sửa**. Autopilot tự thử sửa câu
không đạt trước khi dựng video. Sửa được cả từ Hàn, nghĩa và phiên âm; nghĩa được
đối chiếu và lấy từ KRDict, rồi chạy lại QA strict. Lưu lịch sử trước/sau và chỉ ghi
bản sửa đạt; thiếu bằng chứng thì giữ nguyên nội dung cũ. Cần key KRDict và ít nhất
một provider AI đã cấu hình.

## v1.3.1 · Duyệt và làm video từ câu đạt QA

Sửa nút duyệt bị khóa đối với câu đã kiểm tra máy. Có thể duyệt tay những câu này
và bấm **Làm video từ câu đã chọn** ngay trong ngân hàng; các nút xuất không còn
bị giấu trong mục đóng. Chi tiết: [AUDIT_V131.md](AUDIT_V131.md).

## v1.3.2 · QA cụm danh từ và bổ sung đủ câu

Hỗ trợ so “chuông/cái chuông” và kiểm tra cụm 2–3 danh từ theo từng thành phần
KRDict kết hợp AI hỏi ngược, thay vì đòi mọi cụm phải có nguyên mục từ. Báo rõ bằng
chứng thành phần và nghĩa KRDict trả về khi lệch. Autopilot thêm lượt bổ sung khi
chưa đủ câu, vẫn giữ ngân sách thời gian. Chi tiết: [AUDIT_V132.md](AUDIT_V132.md).

## v1.4.0 · Hàng đợi 1–100 video và giao diện gọn hơn

Chọn số video trong **Sản xuất**. Mỗi video có tiến trình lưu riêng; video lỗi
tự tạo lại từ đầu, câu thử không xuất hiện trong ngân hàng. Hết lượt thử có nút
**Tiếp tục mục chưa xong**, giữ nguyên MP4 đã hoàn tất. Có backoff cho lỗi API và
khôi phục lượt bị gián đoạn khi mở lại ứng dụng.

**Kho video** hiển thị thành phẩm trước, phân trang 20 video. Công cụ thủ công
nằm trong phần nâng cao; có thùng rác/khôi phục và dọn bản nháp AI thừa của bản
cũ. Không xóa câu đã dùng trong video. Thiết lập chủ đề/QA nằm trong phần nâng
cao, gộp các nút chức năng trùng. [Audit, kiểm thử và giới hạn](AUDIT_V140.md).


## v1.4.1 · Bộ nhớ câu hỏi local và bản audit

Lưu chống trùng bền vững qua xóa nháp, retry và sửa đáp án; sao lưu/gộp JSONL
trong Thiết lập. QA v4 kiểm tra nghĩa hiển thị của cả bốn lựa chọn. Sửa lỗi
nhất quán QA/render, bảo vệ HTTP local, dọn MP4 lỗi và tối ưu vẽ khung hình.
Sửa giới hạn timeout khi đồng hồ Windows có độ phân giải thấp.

Đóng bản EXE cũ và sao lưu `%LOCALAPPDATA%\TiengHanSoEasyStudio` trước khi
nâng cấp. Giữ database để duy trì lịch sử; các câu chỉ được máy duyệt theo QA
cũ cần kiểm chứng lại. [Báo cáo và giới hạn](AUDIT_LOCAL_MEMORY.md).


## v1.4.2 · QA cụm sức khỏe và phục hồi khi AI lỗi

Bổ sung bằng chứng KRDict cho mẫu tân ngữ + 하다 và chủ ngữ + tính từ dạng từ
điển; vẫn cần AI hỏi ngược. Sinh câu strict ưu tiên dạng mục từ và nhận phản
hồi QA. Thử provider dự phòng thứ ba đã cấu hình, tôn trọng Retry-After và
báo rõ lỗi AI 503. [Chi tiết, kiểm thử và giới hạn](HOTFIX_V142.md).

## Facebook OAuth và đăng đa nền tảng

Trong **Đăng video**, dùng một form chung: chọn MP4, tích **Facebook Reels**,
**YouTube Shorts**, **Instagram Reels**, sửa tiêu đề/mô tả rồi chọn **Lên lịch**
hoặc **Đăng ngay**. Studio lưu toàn bộ lựa chọn trong một giao dịch; nếu một
nền tảng chưa kết nối hoặc đã có lịch cho MP4 này thì không tạo lịch dở dang.
Các lượt tải lên được chạy song song (tối đa ba lượt), có trạng thái riêng.
Thời điểm video xuất hiện tùy thời gian xử lý của từng nền tảng; không bảo đảm
hiển thị cùng một giây. “Đăng ngay” vào hàng đợi và chạy ở lượt worker kế tiếp
(thông thường trong 30 giây nếu worker rảnh). Giữ Studio chạy.
Lịch Facebook cũ được giữ lại và hiển thị cùng lịch đa nền tảng. Khi kết quả
upload không chắc chắn, tác vụ chuyển `needs_review`, không tự đăng lại.

Để kết nối Fanpage qua OAuth:

1. Tạo Meta App của bạn và cấu hình Facebook Login. Trong phần kết nối
   Facebook của Studio, mở **Cấu hình Meta App**, nhập App ID và App Secret
   trên máy cục bộ, rồi lưu. Không dùng mật khẩu Facebook.
2. Cấu hình redirect URI chính xác như Studio hiển thị (mặc định
   `http://127.0.0.1:8765/api/facebook/oauth/callback`). Meta phải chấp nhận
   URI loopback này cho cấu hình/phương thức phát triển của App; không tắt
   kiểm tra redirect hoặc công khai dashboard để vượt yêu cầu HTTPS của Meta.
   Nếu App không cho phép callback cục bộ, dùng Page Access Token thủ công.
3. Chọn **Đăng nhập Facebook qua OAuth**, cấp quyền `pages_show_list`,
   `pages_read_engagement`, `pages_manage_posts`. App ở chế độ development
   bị giới hạn theo vai trò/tester và quyền tài sản; sử dụng rộng hơn cần
   các điều kiện App Review/Advanced Access/Business Verification của Meta.
4. Sau khi trình duyệt báo hoàn tất, quay lại Studio, **Tải Page**, chọn Page
   rồi **Kết nối Page đã chọn**. Phiên chọn Page hết hạn sau 10 phút.

OAuth code/state dùng một lần; Page token chỉ ở máy chủ cục bộ, không đưa
vào danh sách Page trên trình duyệt. App Secret được lưu như OAuth client
YouTube: Windows DPAPI trên Windows; Linux dùng file riêng với quyền 0600
(không mã hóa bằng DPAPI). Token có thể hết hạn/bị thu hồi và cần kết nối lại.
Đọc được Page chưa chứng minh quyền đăng Reels.

YouTube vẫn cần Google OAuth Desktop client; mặc định upload **riêng tư**,
đổi sang **công khai** nếu muốn phát hành công khai. Instagram cần tài khoản
Professional và URL HTTPS công khai chứa chính MP4 đã chọn; Studio không tự
host file. TikTok hiện vẫn dùng gói đăng thủ công.

OAuth và upload thật cần kiểm chứng riêng với Meta App/tài khoản của bạn.
Các kiểm thử offline dùng API giả lập, không thay thế App Review hay lần
đăng thử thực tế.

## v1.5.0 · Audit, Facebook OAuth và đăng chung nhiều nền tảng

Xem [báo cáo audit v1.5.0](AUDIT_V150.md) để biết lỗi, nguyên nhân, bản sửa,
benchmark và giới hạn. Lịch mới giữ binding tài khoản đích; lịch cũ thiếu binding
chuyển `needs_review` để kiểm tra thủ công trước khi đăng lại. Chọn MP4 bằng đường
dẫn chính xác trong form đa nền tảng; không còn chọn nhầm giữa các file trùng tên.
Đóng EXE cũ và sao lưu thư mục dữ liệu trước khi cập nhật.

## v1.5.1 · QA sở thích và khôi phục nút sản xuất

Nhận diện cấu trúc sở thích `사진찍기`, `그림그리기`, `음악감상` bằng thành phần
KRDict + AI hỏi ngược. Ưu tiên sửa nghĩa hiển thị thay vì đổi từ Hàn đang đúng;
không viết lại đáp án khi reviewer chỉ bị lỗi dịch vụ. Sửa nút sản xuất bị khóa
sau tác vụ tự sửa. Gemini 503 vẫn cần dịch vụ phục hồi hoặc provider dự phòng
đã cấu hình. Xem [ghi chú hotfix](HOTFIX_V151.md).

## v1.6.0 · Bắt buộc nguyên mục từ KRDict và thử key khi Gemini 503

Mọi chủ đề dùng cùng quy tắc: cả bốn đáp án phải có nguyên mục từ, mã mục từ
và bản dịch Việt từ KRDict; không duyệt chỉ bằng ghép thành phần hoặc AI-only.
Không có từ đúng nghĩa thì tìm câu thay thế trong cùng chủ đề, kiểm chứng lại
và lưu lịch sử. Duyệt tay không bỏ qua yêu cầu trước khi xuất video.

Gemini 503 thử lần lượt các key còn lại trong pool cho tạo câu/QA/sửa/SEO,
hiển thị vị trí key đang thử. Bản mới giữ giới hạn thời gian, Retry-After và
RetryInfo; khi 429 chỉ nghỉ key bị giới hạn, dùng key còn sẵn sàng trong pool. Câu cũ thiếu QA v5 cần kiểm chứng lại; video đã xuất giữ nguyên.
Xem [quy tắc và kiểm chứng v1.6.0](QA_V160.md).

## v1.6.1 · Lấy mục từ KRDict trước khi chọn câu thay thế

Luồng sửa lấy danh sách mục từ và nghĩa Việt thật từ KRDict, rồi cho AI chọn
mã trong danh sách để tạo câu thay thế cùng chủ đề. Sửa lỗi `Invalid blind
review fields` bằng schema, mã lựa chọn A–D và thử lại lỗi định dạng có giới hạn.
Hiển thị riêng số câu đủ bốn mục từ và số câu đạt QA; giữ kiểm tra nghiêm ngặt,
lịch sử và bộ nhớ chống trùng. Xem [nguyên nhân và kiểm chứng](QA_V161.md).

## Nhật ký kiểm chứng cuối cùng KRDict

Mục Sản xuất có nhật ký trực tiếp “KRDict kiểm chứng cuối cùng: ĐẠT / CHƯA ĐẠT”.
Kết quả được ghi sau khi lưu QA của câu và kiểm tra lại điều kiện trước khi dựng MP4.
Mở một dòng để xem mã mục từ, nghĩa Việt, nguồn API/cache, thời gian và mã nội dung;
có thể tải bằng chứng JSON. Nhật ký lưu trong SQLite, giữ lại sau khi đóng app.
Lọc theo lượt sản xuất, bấm Xem cũ hơn để phân trang lịch sử hoặc Về trực tiếp để theo dõi.
QA thiếu, cũ hoặc chưa đạt vẫn chặn xuất video. AI không có quyền quyết định kết quả cuối.

API đọc nhật ký: GET /api/qa-log?final_only=1&limit=100. Dùng after cho các bản ghi mới,
before cho trang cũ hơn, run_id để lọc lượt. Mỗi trang tối đa 200 bản ghi; không chứa API key.

## Giữ bộ nhớ chống lặp khi xóa video/cache

Lịch sử câu hỏi và đáp án nằm trong SQLite, độc lập với MP4 và âm thanh cache.
App còn tự lưu file nén **question-memory.jsonl.gz** cạnh studio.sqlite3 khi mở app,
trước mỗi lần dựng video và trước khi dọn cache. File này chỉ chứa lịch sử chữ;
không chứa MP4, âm thanh hay API key. Ghi file tạm rồi thay thế nguyên tử để giữ
bản sao trước đó khi ghi lỗi. Mở app sẽ tự gộp bản nhớ vào SQLite, không xóa lịch sử hiện có.

Sau khi đăng xong trên các nền tảng cần dùng, không còn lịch chờ/đang xử lý và app
không đang dựng/xem thử/đăng video, bạn có thể xóa MP4 và _thumbnail.jpg trong Explorer.
Dùng nút Xóa cache ở Thiết lập & dọn dẹp để dọn âm thanh/preview được app nhận diện.
Các bài đó vẫn bị bộ nhớ chống trùng chặn trong những lần tạo tiếp theo.

Giữ thư mục dữ liệu của app, đặc biệt studio.sqlite3 và question-memory.jsonl.gz.
Mục Bộ nhớ câu hỏi local hiển thị đường dẫn, dung lượng, ngày cập nhật và cho tải bản nén
để giữ ở thư mục khác. Khi chuyển máy, đặt file nhớ nén vào thư mục dữ liệu trước khi mở app,
hoặc dùng nút Gộp vào bộ nhớ hiện tại. Bản nhớ chỉ khôi phục chống lặp, không khôi phục
video, thiết lập, API key hay lịch đăng. Giữ SQLite nếu muốn giữ cả các dữ liệu đó.

GET /api/memory/export?compressed=1 tải gzip; endpoint cũ vẫn trả JSONL.
POST /api/memory/import nhận text (JSONL) hoặc gzip_base64. Dashboard nhận file tối đa 8 MB
và tối đa 64 MB sau giải nén; CLI vẫn hỗ trợ file lớn. Nhập lỗi không gộp dở dang.

## Hạ cấp về bản dùng bảng lịch cũ

Không hỗ trợ mở trực tiếp DB đã migrate bằng EXE trước khi gộp hàng đợi.
`jobs` và `outbound_posts` là view trong DB mới; EXE cũ tạo index trên chúng sẽ
báo `views may not be indexed`. Bản snapshot `studio.pre-publication-queue*.sqlite3`
đã được kiểm tra khôi phục bằng code tại ac796d7, nhưng chỉ có dữ liệu tại thời điểm
sao lưu. Cài lại EXE không tự chuyển ngược database.

Trong Thiết lập & dọn dẹp, dùng **Tải DB tương thích bản cũ · lịch tạm dừng**.
Bản riêng này lấy dữ liệu hiện tại qua SQLite backup, gồm dữ liệu trong WAL,
chuyển hai view về bảng và giữ câu hỏi, QA, bộ nhớ, ID lịch cùng tài khoản gắn với lịch.
Database đang dùng không đổi. Đã chạy mở bản xuất bằng Store tại ac796d7;
quy tắc QA và tính năng khi dùng lại sẽ theo EXE cũ.

Lịch scheduled/publishing/submitted, thumbnail chưa xong trong bản xuất chuyển
sang needs_review. Đối soát bài đã đăng trước khi chủ động đặt lịch lại.

1. Tải bản tương thích, rồi đóng tất cả Studio và worker.
2. Sao lưu toàn bộ thư mục dữ liệu hiện tại. EXE dùng cùng thư mục dữ liệu dù
   bạn đặt EXE ở thư mục khác; xem đường dẫn hiển thị trong app.
3. Trong đúng thư mục dữ liệu đó, chuyển studio.sqlite3 và các file -wal/-shm
   nếu có sang nơi lưu riêng. Chép bản tương thích vào, đổi tên thành studio.sqlite3.
   Giữ cấu hình/key. Không ghép WAL/SHM từ DB khác vào bản này.
4. Mở EXE cũ, kiểm tra nội dung và các bài trên nền tảng trước khi bật lại lịch.

Bản xuất là ảnh chụp ở thời điểm tải. Dữ liệu phát sinh sau đó chỉ nằm trong
DB mới được lưu riêng. File nhớ JSONL.gz chỉ bảo vệ chống lặp, không thay thế
backup SQLite cho lịch đăng/QA. Nếu chọn snapshot trước migration thay vì bản
xuất mới, có thể thiếu dữ liệu mới và còn lịch cũ sẽ tự chạy nếu không tạm dừng.

CLI cũng có thể tạo bản riêng khi không dùng giao diện:

```bash
python main.py --data data export-legacy-db studio.legacy-compatible.sqlite3
```

## Cấu hình thời gian chờ mặc định khi gặp 429

Đặt biến môi trường RATE_LIMIT_COOLDOWN_SECONDS (mặc định 120 giây, nhận 1..86400).
Có thể ghi đè theo provider bằng GEMINI_RATE_LIMIT_COOLDOWN_SECONDS,
GROQ_RATE_LIMIT_COOLDOWN_SECONDS, OPENROUTER_RATE_LIMIT_COOLDOWN_SECONDS.
Để trống biến riêng thì dùng giá trị chung. Retry-After và Gemini RetryInfo hợp lệ
luôn được ưu tiên, kể cả khi ngắn hoặc dài hơn giá trị cấu hình.

Đóng app trước khi mở lại với biến môi trường mới. Ví dụ PowerShell:

```powershell
$env:RATE_LIMIT_COOLDOWN_SECONDS = "60"
$env:GEMINI_RATE_LIMIT_COOLDOWN_SECONDS = "90"
.\TiengHanSoEasyStudio.exe
```

Các giá trị là biến môi trường của tiến trình; app không tự đọc file .env.
Pool vẫn dùng round-robin giữa các key sẵn sàng và giữ nguyên cooldown đã nhận.
Các key cùng dự án có thể chia sẻ quota, không bảo đảm thêm key sẽ tăng hạn mức.

Thông báo hàng đợi hiển thị nguyên nhân cụ thể khi bị chặn hoặc chờ thử lại,
bao gồm thiếu key và HTTP 429 của KRDict, kể cả khi đã hết lượt thử.
KRDict không khả dụng chặn các câu chưa đạt kiểm chứng; MP4 đã dựng và lịch đăng
của chúng không phụ thuộc vào một cuộc gọi KRDict mới.

API POST /api/cache/clear yêu cầu confirmed=true và older_than_days là số nguyên
0..3650. Giá trị 0 phải được gửi tường minh để chọn toàn bộ cache; thiếu trường,
null, chuỗi hoặc boolean bị từ chối và không xóa file.

Các trường chẩn đoán lỗi được lọc trước khi cắt ngắn, ghi vào lịch sử sản xuất
và trả JSON cho giao diện. Bộ lọc nhận diện credential đã được ứng dụng đọc trong
phiên, biến môi trường API của app, Bearer/Basic, nhãn key/token và query/fragment
trong URL lỗi. Mã HTTP và thời gian chờ được giữ. Client AI/KRDict tiếp tục dùng
thông báo HTTP cố định thay cho body lỗi nhà cung cấp; bộ lọc bảo vệ thêm các nhánh
exception tổng quát. Bộ lọc chỉ áp dụng cho trường chẩn đoán, giữ nội dung bài,
caption và URL sản phẩm. Dữ liệu lỗi cũ được lọc khi đọc/trả JSON; chức năng này
không xóa dữ liệu đã ghi trong các bản SQLite hoặc log cũ.

Bộ đăng ký credential nằm riêng trong `studio/secret_registry.py`. Biến môi trường
được đọc khi khởi tạo dịch vụ (hoặc lần đầu dùng bộ lọc), không đọc lại ở mỗi
thông báo. Key/token nhập hoặc đọc qua các client vẫn đăng ký ngay trong phiên;
nếu code thay biến môi trường khi app đang chạy, gọi `refresh_environment_secrets()`
hoặc khởi động lại. Giá trị cũ vẫn được nhớ để che thông báo đến muộn.

Nhãn văn bản `key: từ khóa` được giữ nguyên; trường JSON key, key=value và các
nhãn credential cụ thể vẫn được che. Nhận diện thêm percent-encoding trộn
(tối đa hai lớp) và tiền tố credential đã đăng ký dài ít nhất 12 ký tự khi bị
cắt ở cuối thông báo hoặc có dấu ba chấm. Không cam kết nhận diện mọi mảnh
khóa hay mọi cách mã hóa. Bộ lọc dùng lại nhánh JSON không đổi và chỉ lọc mỗi
chuỗi chẩn đoán giống nhau một lần trong một response.
