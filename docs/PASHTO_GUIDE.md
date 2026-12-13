# JAXORA AI — د Termux لارښود (پښتو)

## ۱. نصبول (له ZIP څخه)

ZIP فایل ډاونلوډ کړئ، بیا په Termux کې دا ټول بلاک کاپي او پېسټ کړئ:

```bash
cd ~
pkg update -y && pkg install -y python unzip git
cp ~/storage/downloads/JAXORA-AI-v1.0.1.zip ~/
unzip -o JAXORA-AI-v1.0.1.zip
cd JAXORA-AI
cat VERSION
ls docs/PASHTO_GUIDE.md render.yaml app/bot/handlers.py
pip install -r requirements.txt
```

که `VERSION` کې `1.0.1` ښکاره شي، استخراج سم شوی دی.

## ۲. د .env فایل جوړول (ټول ارزښتونه جلا جلا)

لومړی په ټیلیګرام کې له **@BotFather** څخه بوټ جوړ کړئ او ټوکن واخلئ.
خپل د ټیلیګرام ID د **@userinfobot** څخه واخلئ.
د OpenAI کیلي له OpenAI ویب‌سایټ څخه واخلئ.

بیا دا بلاک کاپي کړئ او خپل ارزښتونه پکې واچوئ (هر ارزښت جلا کرښه ده):

```bash
cd ~/JAXORA-AI
cat > .env <<'EOF'
TELEGRAM_BOT_TOKEN=PASTE_YOUR_BOT_TOKEN_HERE
ADMIN_IDS=PASTE_YOUR_TELEGRAM_ID_HERE
ALLOWED_USER_IDS=
OPENAI_API_KEY=PASTE_YOUR_OPENAI_KEY_HERE
OPENAI_MODEL=gpt-4o-mini
OPENAI_TRANSCRIPTION_MODEL=gpt-4o-mini-transcribe
DATABASE_URL=sqlite+aiosqlite:///./jaxora.db
API_HOST=127.0.0.1
API_PORT=8000
TAVILY_API_KEY=
DEFAULT_LANGUAGE=ps
RATE_LIMIT_PER_MINUTE=20
MAX_INPUT_CHARS=8000
MEMORY_RETENTION_DAYS=0
EOF
python scripts/check_env.py
```

⚠️ خپل ټوکن او کیلي هېڅکله په چټ کې مه لېږئ او GitHub ته یې مه پورته کوئ.
یوازې په .env فایل کې یې کېږدئ.

## ۳. چلول او ازمېښت

```bash
cd ~/JAXORA-AI
python main.py
```

بیا په ټیلیګرام کې خپل بوټ ته لاړ شئ او دا وازمویئ:

```
/start
/help
/status
/ask سلام، ته څوک یې؟
/memory add زه شین چای خوښوم
/memory
/tasks add کتاب ولوله
/tasks
```

غږیز پیغام، سند (txt/md/pdf) او عکس هم لېږلی شئ.
د بندولو لپاره په Termux کې `Ctrl + C` ووهئ.

یوازې بوټ: `python main.py --bot-only`
یوازې API: `python main.py --api-only` (بیا په براوزر کې http://127.0.0.1:8000/health)

ازموینې (ټېسټونه):

```bash
pip install -r requirements-dev.txt
python -m pytest -q
```

## ۴. GitHub ته پورته کول (شخصي / Private ذخیره)

۱. په GitHub ویب‌سایټ کې نوې ذخیره جوړه کړئ: نوم `jaxora-ai`، **Private** وټاکئ،
README مه ورزیاتوئ (تشه ذخیره).
۲. بیا په Termux کې دا بلاک کاپي کړئ (خپل کارن‌نوم واچوئ):

```bash
cd ~/JAXORA-AI
cat VERSION
git init
git add .
git status
git commit -m "JAXORA AI v1.0.1"
git branch -M main
git remote add origin https://github.com/YOUR_GITHUB_USERNAME/jaxora-ai.git
git push -u origin main
```

⚠️ مخکې له `git commit` څخه وګورئ چې `.env` او `jaxora.db` په `git status` کې
نه ښکاري. که ښکاره شي، مه یې پورته کوئ.

## ۵. په Render کې چلول (ټېسټ)

لومړی پروژه GitHub ته پورته کړئ (۴ برخه). بیا:

۱. په Render ویب‌سایټ کې **New +** ← **Web Service** وټاکئ او خپله
**Private** GitHub ذخیره (`jaxora-ai`) ورسره ونښلوئ.
۲. دا ارزښتونه وټاکئ:

```
Name: jaxora-ai
Branch: main
Runtime: Python 3
Build Command: pip install -r requirements-prod.txt
Start Command: python main.py
Plan: Free
```

(په ذخیره کې `render.yaml` هم شته؛ که Render یې پخپله وپېژني،
همدا ارزښتونه به ډک شي.)

۳. **Environment Variables** کې هر ارزښت جلا جلا اضافه کړئ
(خپل اصلي ارزښتونه واچوئ، په چټ کې یې مه لېږئ):

```
TELEGRAM_BOT_TOKEN=PASTE_YOUR_BOT_TOKEN_HERE
ADMIN_IDS=PASTE_YOUR_TELEGRAM_ID_HERE
ALLOWED_USER_IDS=
OPENAI_API_KEY=PASTE_YOUR_OPENAI_KEY_HERE
OPENAI_MODEL=gpt-4o-mini
OPENAI_TRANSCRIPTION_MODEL=gpt-4o-mini-transcribe
DATABASE_URL=sqlite+aiosqlite:///./jaxora.db
DEFAULT_LANGUAGE=ps
TAVILY_API_KEY=
RATE_LIMIT_PER_MINUTE=20
MAX_INPUT_CHARS=8000
MEMORY_RETENTION_DAYS=0
```

⚠️ `PORT` مه اضافه کوئ — Render یې پخپله ټاکي او اپ ورسره سمېږي.
`API_HOST` او `API_PORT` هم په Render کې مه اچوئ.

۴. **Create Web Service** ووهئ او انتظار وکړئ چې **Live** شي.
بیا په ټیلیګرام کې بوټ ته `/start` ولېږئ.

**مهم ټکي:**

- که وروسته نوی کوډ GitHub ته پورته کړئ او Render پخپله تازه نه شي:
  په Render کې **Manual Deploy** ← **Deploy latest commit** ووهئ.
- **Free پلان ویده کېږي:** که ۱۵ دقیقې څوک ورته رانه شي، سروس
  ویده کېږي او بوټ ځواب نه ورکوي. د راویښولو لپاره د سروس لینک
  (لکه `https://jaxora-ai.onrender.com/health`) په براوزر کې خلاص کړئ،
  لږ انتظار وکړئ، بیا بوټ ته پیغام ولېږئ.
- **SQLite په Render کې لنډمهاله دی:** پورته `DATABASE_URL` یوازې د
  ټېسټ لپاره دی؛ چې سروس بیا پیل شي، حافظه او دندې له منځه ځي.
- **دایمي معلوماتو لپاره Neon وکاروئ:** په Neon کې وړیا PostgreSQL
  جوړ کړئ، د نښلولو لینک یې کاپي کړئ او هماغسې یې په Render کې د
  `DATABASE_URL` ارزښت وټاکئ، لکه:
  `postgresql://USER:PASSWORD@HOST/DATABASE?sslmode=require`
  (اپ یې پخپله سموي؛ بدلون ته اړتیا نشته.)

## ۶. تازه کول (Update)

۱. نوی ZIP ډاونلوډ کړئ (نوم یې له پخواني څخه جلا وي، لکه `JAXORA-AI-v1.1.0.zip`).
۲. خپل `.env` او `jaxora.db` وساتئ — دا ستاسو تنظیمات او معلومات دي:

```bash
cd ~
cp JAXORA-AI/.env ~/jaxora-env-backup
cp JAXORA-AI/jaxora.db ~/jaxora-db-backup 2>/dev/null || true
cp ~/storage/downloads/JAXORA-AI-v1.1.0.zip ~/
unzip -o JAXORA-AI-v1.1.0.zip
cd JAXORA-AI
cat VERSION
cp ~/jaxora-env-backup .env
cp ~/jaxora-db-backup jaxora.db 2>/dev/null || true
pip install -r requirements.txt
python main.py
```

## ۷. بېرته ګرځېدل (Rollback)

که نوې نسخه کار ونه کړي، پخوانی ZIP بیا استخراج کړئ او خپل ساتل شوی
`.env` او `jaxora.db` بېرته ور واچوئ:

```bash
cd ~
unzip -o JAXORA-AI-v1.0.0.zip
cd JAXORA-AI
cat VERSION
cp ~/jaxora-env-backup .env
cp ~/jaxora-db-backup jaxora.db 2>/dev/null || true
pip install -r requirements.txt
python main.py
```

که GitHub کاروئ: `git log --oneline` وګورئ او پخواني کمېټ ته
`git checkout <commit>` وکړئ.

## ۸. Hostinger VPS (وروسته پړاو)

په پروژه کې `Dockerfile` چمتو دی، نو وروسته به په Hostinger VPS کې
همداسې چلېږي او بوټ به ۲۴ ساعته ویښ وي. دا به جلا پړاو وي؛
اوس یوازې GitHub او Render بس دي.


## ۹. V2 Stage 1 (2.0.0a1) — د ویب بنسټ

دا نسخه د Telegram بوټ نه بدلوي؛ یوازې د ویب پلیټفارم شاته برخه
(backend) ور اضافه کوي: د ویب کارن نوم‌لیکنه/ننوتل، Admin API،
Chat API او د استعمال (usage/quota) سیستم. ویب پاڼه (frontend)،
RAG او Multi-Agent به په راتلونکو پړاوونو کې راځي.

**نوي Environment Variables** (هر یو جلا؛ په Render کې یې هم اضافه کړئ،
په ځانګړي ډول `JWT_SECRET` — بې له هغه ویب ننوتل کار نه کوي):
```
JWT_SECRET=دلته_خپل_اوږد_راز_واچوئ
JWT_ACCESS_MINUTES=30
REFRESH_TOKEN_DAYS=30
ADMIN_EMAILS=ستاسو_ایمیل
CORS_ORIGINS=
API_RATE_LIMIT_PER_MINUTE=120
AI_MODELS=
AI_FALLBACK_MODEL=
AI_RETRY_ATTEMPTS=2
AI_INPUT_PRICE_PER_1K=0.00015
AI_OUTPUT_PRICE_PER_1K=0.0006
QUOTA_FREE_TOKENS=100000
QUOTA_FREE_MESSAGES=200
QUOTA_PRO_TOKENS=1000000
QUOTA_PRO_MESSAGES=2000
QUOTA_BUSINESS_TOKENS=5000000
QUOTA_BUSINESS_MESSAGES=10000
QUOTA_ENTERPRISE_TOKENS=0
QUOTA_ENTERPRISE_MESSAGES=0
```
د `JWT_SECRET` جوړولو لپاره په Termux کې:
```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```
جوړ شوی راز یوازې په `.env` یا Render کې واچوئ — په چټ او GitHub کې یې مه لېږئ.

**تازه کول او GitHub ته پورته کول:**
```bash
cd ~
unzip -o ~/storage/downloads/JAXORA-AI-v2.0-stage1-update.zip -d ~
cd ~/JAXORA-AI
cat VERSION
ls docs/AUDIT_V2.md app/api/v1.py
pip install -r requirements.txt
python -m pytest -q
git add .
git diff --cached --name-only | grep -E '^\.env$|\.db$' && echo "STOP" || echo "OK"
git commit -m "JAXORA AI v2.0.0a1 Stage 1 backend"
git push
```
`cat VERSION` باید `2.0.0a1` وښیي. بیا په Render کې `JWT_SECRET` او
`ADMIN_EMAILS` اضافه کړئ او **Manual Deploy** ووهئ.

## ۱۰. V2 Stage 2 (2.0.0a2) — اسناد (RAG) او Multi-Agent

دا نسخه دوه لوی شیان ور اضافه کوي، د Telegram بوټ نه بدلوي:

**۱. د اسنادو پوهه (RAG):** کارن PDF، DOCX، TXT یا MD سند پورته کوي؛
سیستم یې لولي، په ټوټو یې وېشي او مانا یې (embedding) ساتي. بیا له
سند څخه پوښتنه کېږي او ځواب له سرچینې سره راځي (د فایل نوم او ټوټه).
که ځواب په سند کې نه وي، په رښتیا وایي چې نشته. حافظه هم اوس د مانا
له مخې لټول کېږي. د دې لپاره `OPENAI_API_KEY` پکار دی؛ بې له کیلي
سیستم 503 وایي او جعلي ځواب نه جوړوي.

**۲. Multi-Agent:** ۸ متخصص ایجنټان (څېړنه، کوډ، لیکنه، ډېټا، اسناد،
سوداګري، اتومات، عمومي). سیستم پخپله ټاکي کوم ایجنټ کار وکړي. هر
ایجنټ یوازې خپل اجازه لرونکي وسایل کارولی شي. د حذف کولو کارونه ستا
له تایید پرته نه کېږي. په Telegram کې `/agents` د ایجنټانو لېست ښیي.

**نوي Environment Variables** (هر یو جلا؛ ټول یې اختیاري دي او ډیفالټ
ارزښتونه لري — په Render کې یې اضافه کول اړین نه دي):
```
EMBEDDING_MODEL=text-embedding-3-small
EMBEDDING_PRICE_PER_1K=0.00002
MAX_UPLOAD_MB=10
CHUNK_SIZE=1200
CHUNK_OVERLAP=200
RAG_TOP_K=5
RAG_MIN_SCORE=0.0
MAX_AGENT_STEPS=6
AGENT_MODEL_ROUTING=false
QUOTA_FREE_DOCUMENTS=20
QUOTA_PRO_DOCUMENTS=200
QUOTA_BUSINESS_DOCUMENTS=1000
QUOTA_ENTERPRISE_DOCUMENTS=0
```

**تازه کول او GitHub ته پورته کول:**
```bash
cd ~
unzip -o ~/storage/downloads/JAXORA-AI-v2.0-stage2-update.zip -d ~
cd ~/JAXORA-AI
cat VERSION
ls docs/RAG_AGENTS.md app/agents/registry.py
pip install -r requirements.txt
python -m pytest -q
git add .
git diff --cached --name-only | grep -E '^\.env$|\.db$' && echo "STOP" || echo "OK"
git commit -m "JAXORA AI v2.0.0a2 Stage 2: RAG + multi-agent"
git push
```
`cat VERSION` باید `2.0.0a2` وښیي او `OK` باید راشي. بیا په Render کې
**Manual Deploy → Deploy latest commit** ووهئ. که په Render کې پخوانی
ډیټابېس لرئ، نوي جدولونه په اتومات ډول جوړېږي؛ د بشپړ migration لپاره
`alembic upgrade head` وچلوئ.

## ۱۱. V2 Stage 3 (2.0.0a3) — وېب‌سایټ (Next.js Frontend)

دا نسخه وېب‌سایټ ور اضافه کوي (`frontend/` فولډر). د Telegram بوټ او
سرور (backend) همداسې پاتې دي. په وېب‌سایټ کې: لومړۍ پاڼه، بیې،
ثبت‌نام/ننوتل، خبرې (chat)، اسناد، ایجنټان، حافظه، دندې، تنظیمات
او د مدیر پاڼه. ژبې ۸ دي؛ پښتو، دري او انګلیسي بشپړې دي، نورې
ژبې نیمګړې دي او انګلیسي ته راګرځي. تیاره/روښانه بڼه هم شته.

**په Render کې اوس دوه سروسونه دي:**
۱. `jaxora-ai` — سرور او Telegram بوټ (پخوانی).
۲. `jaxora-frontend` — نوی وېب‌سایټ (Node).

**ترتیب مهم دی:**
۱. لومړی سرور ډیپلوې کړئ او لینک یې یاد کړئ، لکه
   `https://jaxora-ai.onrender.com`
۲. بیا `jaxora-frontend` سروس جوړ کړئ او دا ارزښت ورکړئ:
```
NEXT_PUBLIC_API_URL=https://jaxora-ai.onrender.com
```
   (په پای کې `/` مه اچوئ. که دا ارزښت بدل کړئ، بیا ډیپلوې پکار دی.)
۳. په سرور (`jaxora-ai`) کې دا ارزښت اضافه کړئ او
   **Manual Deploy** ووهئ، کنه براوزر به API بند کړي:
```
CORS_ORIGINS=https://jaxora-frontend.onrender.com
```
۴. په سرور کې دا دوه ارزښتونه هم پکار دي (له Stage 1 څخه):
```
JWT_SECRET=ستا اوږد پټ کوډ
ADMIN_EMAILS=ستا ایمیل
```
   بیا په وېب‌سایټ کې په هماغه ایمیل ثبت‌نام وکړئ، مدیر به شئ.

یادونه: وړیا سروسونه د ۱۵ دقیقو چوپتیا وروسته ویده کېږي، لومړی
خلاصول ورو وي. په Render کې SQLite لنډمهاله دی؛ د دایمي ډېټا لپاره
Neon PostgreSQL وکاروئ. آنلاین تادیه لا نشته — پلان مدیر ټاکي.

**تازه کول او GitHub ته پورته کول:**
```bash
cd ~
unzip -o ~/storage/downloads/JAXORA-AI-v2.0-stage3-update.zip -d ~
cd ~/JAXORA-AI
cat VERSION
ls frontend/package.json frontend/app/page.tsx docs/FRONTEND.md
git add .
git diff --cached --name-only | grep -E '^\.env$|\.db$|node_modules|^\.next' && echo "STOP" || echo "OK"
git commit -m "JAXORA AI v2.0.0a3 Stage 3: Next.js frontend"
git push
```
`cat VERSION` باید `2.0.0a3` وښیي او `OK` باید راشي. بیا په Render کې
دواړه سروسونه **Manual Deploy → Deploy latest commit** کړئ، او پورته
`NEXT_PUBLIC_API_URL` او `CORS_ORIGINS` ارزښتونه واچوئ.

## ۱۲. V2 Stage 4 (2.0.0a4) — نښلونې او تادیه (Integrations + Billing)

په دې پړاو کې دا اضافه شول. هر یو یوازې هغه وخت کار کوي چې خپل
حساب/کیلي ورته واچوئ؛ بې له کیلي په رښتیا وایي «نه دی تنظیم شوی» او
جعلي کار نه کوي:

- **Google (Gmail + Calendar):** په ډشبورډ کې **Integrations** پاڼه
  خلاصه کړئ او **Connect** ووهئ. لومړی په Google Cloud Console کې
  OAuth جوړ کړئ او په Render کې دا ارزښتونه واچوئ (هر یو جلا):
```
INTEGRATION_ENCRYPTION_KEY=PASTE_GENERATED_FERNET_KEY_HERE
GOOGLE_CLIENT_ID=PASTE_YOUR_GOOGLE_CLIENT_ID_HERE
GOOGLE_CLIENT_SECRET=PASTE_YOUR_GOOGLE_CLIENT_SECRET_HERE
GOOGLE_REDIRECT_URI=https://jaxora-ai.onrender.com/api/v1/integrations/google/callback
FRONTEND_URL=https://jaxora-frontend.onrender.com
```
  د encryption کیلي داسې جوړه کړئ (یوازې په Render کې یې واچوئ،
  په چټ کې یې مه لېږئ):
```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```
- **WhatsApp:** د Meta په وېب‌سایټ کې WhatsApp Business اپ جوړ کړئ،
  بیا دا ارزښتونه په Render کې واچوئ:
```
WHATSAPP_ACCESS_TOKEN=PASTE_YOUR_WHATSAPP_TOKEN_HERE
WHATSAPP_PHONE_NUMBER_ID=PASTE_PHONE_NUMBER_ID_HERE
WHATSAPP_VERIFY_TOKEN=CHOOSE_A_RANDOM_VERIFY_TOKEN
WHATSAPP_APP_SECRET=PASTE_META_APP_SECRET_HERE
WHATSAPP_AUTO_REPLY=false
```
  د Webhook لینک په Meta کې دا واچوئ:
  `https://jaxora-ai.onrender.com/api/v1/integrations/whatsapp/webhook`
  یوازې مدیر (admin) پیغام لېږلی او راتلونکي پیغامونه لیدلی شي.
- **Stripe تادیه:** په Stripe کې د Pro/Business/Enterprise بیې جوړې
  کړئ، بیا دا ارزښتونه په Render کې واچوئ:
```
STRIPE_SECRET_KEY=PASTE_YOUR_STRIPE_SECRET_KEY_HERE
STRIPE_WEBHOOK_SECRET=PASTE_YOUR_STRIPE_WEBHOOK_SECRET_HERE
STRIPE_PRICE_PRO=price_PASTE_PRO_PRICE_ID
STRIPE_PRICE_BUSINESS=price_PASTE_BUSINESS_PRICE_ID
STRIPE_PRICE_ENTERPRISE=price_PASTE_ENTERPRISE_PRICE_ID
```
  په Stripe کې Webhook لینک دا واچوئ:
  `https://jaxora-ai.onrender.com/api/v1/billing/webhook`
  بې له دې کیليانو هېڅ پیسې نه اخیستل کېږي او پاڼه به ووایي چې
  تادیه نه ده تنظیم شوې.
- **Developer پاڼه:** Webhooks او API کیليانې له اجازو (scopes) سره.

بشپړ انګلیسي لارښود: `docs/INTEGRATIONS_BILLING.md`.

**تازه کول او GitHub ته پورته کول:**
```bash
cd ~
unzip -o ~/storage/downloads/JAXORA-AI-v2.0-stage4-update.zip -d ~
cd ~/JAXORA-AI
cat VERSION
ls docs/INTEGRATIONS_BILLING.md frontend/app/dashboard/integrations/page.tsx
git add .
git diff --cached --name-only | grep -E '^\.env$|\.db$|node_modules|^\.next' && echo "STOP" || echo "OK"
git commit -m "JAXORA AI v2.0.0a4 Stage 4: integrations and billing"
git push
```
`cat VERSION` باید `2.0.0a4` وښیي او `OK` باید راشي. بیا په Render کې
دواړه سروسونه **Manual Deploy → Deploy latest commit** کړئ او پورته
ارزښتونه چې غواړئ واچوئ (ټول اختیاري دي).

## ۱۳. V2.0.0 وروستۍ نسخه (Stage 5) — امنیت او چلول

دا وروستۍ V2 نسخه ده. نوي شیان:

- **خوندي ننوتل:** Refresh ټوکن اوس په httpOnly cookie کې دی (په
  براوزر کې نه ښکاري). په Settings کې **MFA** (دوه پړاوه امنیت)
  فعالولی شې — Authenticator اپ ته اړتیا لري.
- **ایمیل تایید او پاسورډ بدلول:** یوازې هغه وخت کار کوي چې په
  سرور کې SMTP تنظیم وي، کنه په رښتیا به ووایي چې نه دی تنظیم شوی.
- **Google ننوتل:** که Google تنظیم وي، په Login پاڼه کې تڼۍ ښکاري.
- **Redis / Celery / pgvector:** اختیاري دي. په Render وړیا کې یې
  خالي پرېږده — هر څه به همداسې کار کوي (jobs به همدلته چلېږي).
  په Hostinger VPS کې په خپله فعالېږي.

**GitHub ته پورته کول (update ZIP):**
```bash
cd ~
unzip -o ~/storage/downloads/JAXORA-AI-v2.0.0-update.zip -d ~
cd ~/JAXORA-AI
cat VERSION
ls docs/RELEASE_2.0.0.md docker-compose.prod.yml
git add .
git diff --cached --name-only | grep -E '^\.env$|\.db$|node_modules|^\\.next' && echo "STOP" || echo "OK"
git commit -m "JAXORA AI v2.0.0: Stage 5 quality, deployment, auth hardening"
git push
```
`cat VERSION` باید `2.0.0` وښیي او `OK` باید راشي.

**Render کې چلول (ټېسټ):** بشپړ ګامونه په `docs/DEPLOY_RENDER.md`
کې دي. لنډیز: دواړه سروسونه Manual Deploy کړه، په backend کې دا
نوي ارزښتونه وګوره (هر یو جلا):
```
COOKIE_SECURE=true
COOKIE_SAMESITE=lax
LOG_FORMAT=json
CORS_ORIGINS=https://jaxora-frontend.onrender.com
FRONTEND_URL=https://jaxora-frontend.onrender.com
```
بیا `https://jaxora-ai.onrender.com/health/deep` خلاص کړه — باید
`version: 2.0.0` او database `ok` وښیي. اختیاري ارزښتونه
(SMTP، Google login، Redis، Sentry) په هماغه لارښود کې جلا جلا
لیکل شوي دي؛ بې له هغو هم بوټ او وېب‌سایټ کار کوي.

**Hostinger VPS (وروسته، دایمي کور):** بشپړ ګامونه په
`docs/DEPLOY_HOSTINGER.md` کې دي: ډومین، Docker، `.env`، TLS
سرټیفیکېټ، بیا یوازې دا کمانډ:
```bash
bash scripts/deploy_hostinger.sh
```
بېک‌اپ: `bash scripts/backup.sh` — بېرته راګرځول:
`bash scripts/restore.sh backups/<file>`.


## ۱۴. وړیا کیلي سره ټېسټ (2.0.2)

لومړی په وړیا کیلي وازمایه، د پیسو کیلي وروسته. بشپړ لارښود په
`docs/FREE_KEYS.md` کې دی. تر ټولو ښه وړیا انتخاب **Gemini** دی
(کارت نه غواړي):

۱. `aistudio.google.com/apikey` خلاص کړه، په Google ننوځه،
**Create API key** ووهه او کیلي کاپي کړه.
۲. په Render کې backend سروس → Environment → دا دوه ارزښتونه
جلا جلا واچوه:
```
AI_PROVIDER=gemini
GEMINI_API_KEY=ستا وړیا کیلي دلته
```
۳. **Manual Deploy → Deploy latest commit** ووهه، بیا بوټ ته
پوښتنه ولېږه. ماډل پخپله `gemini-2.5-flash` دی، اسنادو لټون
هم کار کوي. یوازې غږیز پیغام OpenAI کیلي غواړي — بوټ به درته
ووایي چې پیغام ولیکه.
نور وړیا انتخابونه: Groq (`console.groq.com`) او OpenRouter
(`openrouter.ai`) — په لارښود کې یې ارزښتونه شته. وړیا لټون:
Tavily. وړیا ډېټابېس: Neon.


## ۱۵. د Telegram مینو او اډمین پینل (2.0.3)

اوس بوټ یوازې امرونه نه دي؛ تڼۍ هم لري:

- `/start` یا `/menu` — اصلي مینو خلاصوي: له AI سره خبرې، ایجنټان،
  حافظه، دندې، لټون، حالت، تنظیمات او مرسته.
- که ستا Telegram ID په `ADMIN_IDS` کې وي، په مینو کې به
  **🛠 اډمین پینل** هم ښکاري. `/admin` هم همدا پینل خلاصوي.
- په اډمین پینل کې احصائیه، کاروونکي، پلګینونه او د سیستم حالت شته.
  د کاروونکي ځنډول او فعالول په تڼیو کېږي.
- عادي کاروونکی اډمین پینل نه ویني.
- `/status` اوس AI provider او ماډل دواړه ښيي.
