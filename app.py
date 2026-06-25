import requests
from flask import Flask, render_template, request, jsonify, session, redirect, url_for, flash, Response
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime
import google.generativeai as genai
import io
import os
from gtts import gTTS
from functools import wraps
from dotenv import load_dotenv
from flask_mail import Mail, Message
import secrets
from datetime import datetime, timedelta


load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), '.env'))
print("MAIL USER:", os.getenv('MAIL_USERNAME'))
print("KEY1 =", os.environ.get('GEMINI_KEY_1', 'NOT FOUND'))


app = Flask(__name__)
app.config['SECRET_KEY'] = 'localscout-secret-key-change-in-production'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///localscout.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

app.config['MAIL_SERVER']   = 'smtp.gmail.com'
app.config['MAIL_PORT']     = 587
app.config['MAIL_USE_TLS']  = True
app.config['MAIL_USERNAME'] = os.getenv('MAIL_USERNAME', '')
app.config['MAIL_PASSWORD'] = os.getenv('MAIL_PASSWORD', '')
app.config['MAIL_DEFAULT_SENDER'] = os.getenv('MAIL_DEFAULT_SENDER', '')

mail = Mail(app)


db = SQLAlchemy(app)

ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY", "")
ELEVENLABS_VOICE_ID = "pNInz6obpgDQGcFmaJgB"  # default voice "Rachel" - multilingual

# ── Models ────────────────────────────────────────────────────────────────────

class User(db.Model):
    id          = db.Column(db.Integer, primary_key=True)
    name        = db.Column(db.String(100), nullable=False)
    email       = db.Column(db.String(150), unique=True, nullable=False)
    password    = db.Column(db.String(200), nullable=False)
    created_at  = db.Column(db.DateTime, default=datetime.utcnow)
    chats       = db.relationship('ChatHistory', backref='user', lazy=True)

class PasswordResetToken(db.Model):
    id         = db.Column(db.Integer, primary_key=True)
    user_id    = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    token      = db.Column(db.String(100), unique=True, nullable=False)
    expires_at = db.Column(db.DateTime, nullable=False)
    used       = db.Column(db.Boolean, default=False)

    user = db.relationship('User', backref='reset_tokens')

    @property
    def is_valid(self):
        return not self.used and datetime.utcnow() < self.expires_at


class ChatHistory(db.Model):
    id          = db.Column(db.Integer, primary_key=True)
    user_id     = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    city        = db.Column(db.String(100))
    role        = db.Column(db.String(10))   # 'user' or 'assistant'
    message     = db.Column(db.Text, nullable=False)
    page        = db.Column(db.String(50))   # 'chat','safety','budget','gems'
    timestamp   = db.Column(db.DateTime, default=datetime.utcnow)

# ── Gemini key failover ────────────────────────────────────────────────────────

GEMINI_KEYS = [
    os.environ.get('GEMINI_KEY_1',  ''),
    os.environ.get('GEMINI_KEY_2',  ''),
    os.environ.get('GEMINI_KEY_3',  ''),
    os.environ.get('GEMINI_KEY_4',  ''),
    os.environ.get('GEMINI_KEY_5',  ''),
    os.environ.get('GEMINI_KEY_6',  ''),
    os.environ.get('GEMINI_KEY_7',  ''),
    os.environ.get('GEMINI_KEY_8',  ''),
    os.environ.get('GEMINI_KEY_9',  ''),
    os.environ.get('GEMINI_KEY_10', ''),
]

def call_gemini(prompt: str) -> str:
    for key in GEMINI_KEYS:
        if not key:
            continue
        try:
            genai.configure(api_key=key)
            model = genai.GenerativeModel('gemini-2.5-flash')
            response = model.generate_content(prompt)
            return response.text
        except Exception as e:
            print(f'[Gemini] Key failed: {e}')
            continue
    return "All API keys exhausted or unavailable. Please try again later."

# ── Auth decorator ─────────────────────────────────────────────────────────────

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated

# ── Auth routes ────────────────────────────────────────────────────────────────

@app.route('/')
def index():
    if 'user_id' in session:
        return redirect(url_for('home'))
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email    = request.form.get('email', '').strip()
        password = request.form.get('password', '')
        user = User.query.filter_by(email=email).first()
        if user and check_password_hash(user.password, password):
            session['user_id']   = user.id
            session['user_name'] = user.name
            return redirect(url_for('home'))
        flash('Invalid email or password.', 'error')
    return render_template('login.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        name     = request.form.get('name', '').strip()
        email    = request.form.get('email', '').strip()
        password = request.form.get('password', '')
        if User.query.filter_by(email=email).first():
            flash('Email already registered.', 'error')
        else:
            user = User(name=name, email=email,
                        password=generate_password_hash(password))
            db.session.add(user)
            db.session.commit()
            session['user_id']   = user.id
            session['user_name'] = user.name
            return redirect(url_for('home'))
    return render_template('register.html')

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

@app.route('/forgot-password', methods=['GET', 'POST'])
def forgot_password():
    if request.method == 'POST':
        email = request.form.get('email', '').strip()
        user  = User.query.filter_by(email=email).first()

        # Always show the same message (prevents email enumeration)
        success_msg = 'If that email is registered, a reset link has been sent.'

        if user:
            # Invalidate any existing unused tokens for this user
            PasswordResetToken.query.filter_by(
                user_id=user.id, used=False
            ).update({'used': True})
            db.session.commit()

            token     = secrets.token_urlsafe(32)
            expires   = datetime.utcnow() + timedelta(hours=1)
            prt       = PasswordResetToken(user_id=user.id, token=token, expires_at=expires)
            db.session.add(prt)
            db.session.commit()

            reset_url = url_for('reset_password', token=token, _external=True)

            try:
                msg = Message(
                    subject='LocalScout – Reset Your Password',
                    recipients=[user.email]
                )
                msg.html = f"""
                <div style="font-family:sans-serif;max-width:480px;margin:auto">
                  <h2 style="color:#2d6a4f">🧭 LocalScout</h2>
                  <p>Hi <strong>{user.name}</strong>,</p>
                  <p>We received a request to reset your password. Click the button below —
                     this link expires in <strong>1 hour</strong>.</p>
                  <a href="{reset_url}"
                     style="display:inline-block;background:#2d6a4f;color:#fff;
                            padding:12px 24px;border-radius:8px;text-decoration:none;
                            font-weight:bold;margin:16px 0">
                    Reset My Password →
                  </a>
                  <p style="color:#666;font-size:13px">
                    If you didn't request this, you can safely ignore this email.
                  </p>
                  <hr style="border:none;border-top:1px solid #eee">
                  <p style="color:#999;font-size:12px">
                    If the button doesn't work, copy this link:<br>
                    <a href="{reset_url}">{reset_url}</a>
                  </p>
                </div>
                """
                mail.send(msg)
            except Exception as e:
                print(f'[Mail] Failed to send reset email: {e}')
                # In dev: print the link so you can still test
                print(f'[Dev] Reset link: {reset_url}')
                # REMOVE these 2 lines before deploying to production
                if app.debug:
                    flash(f'[DEV MODE] Reset link: {reset_url}', 'info')

        flash(success_msg, 'info')
        return redirect(url_for('forgot_password'))

    return render_template('forgot_password.html')


@app.route('/reset-password/<token>', methods=['GET', 'POST'])
def reset_password(token):
    prt = PasswordResetToken.query.filter_by(token=token).first()

    if not prt or not prt.is_valid:
        flash('This reset link is invalid or has expired. Please request a new one.', 'error')
        return redirect(url_for('forgot_password'))

    if request.method == 'POST':
        password = request.form.get('password', '')
        confirm  = request.form.get('confirm_password', '')

        if len(password) < 8:
            flash('Password must be at least 8 characters.', 'error')
            return render_template('reset_password.html', token=token)

        if password != confirm:
            flash('Passwords do not match.', 'error')
            return render_template('reset_password.html', token=token)

        prt.user.password = generate_password_hash(password)
        prt.used = True
        db.session.commit()

        flash('Password updated! You can now sign in.', 'success')
        return redirect(url_for('login'))

    return render_template('reset_password.html', token=token)


# ── Main pages ────────────────────────────────────────────────────────────────

@app.route('/home')
@login_required
def home():
    return render_template('home.html', name=session.get('user_name'))

@app.route('/explore')
@login_required
def explore():
    return render_template('explore.html')

@app.route('/safety')
@login_required
def safety():
    return render_template('safety.html')

@app.route('/budget')
@login_required
def budget():
    return render_template('budget.html')

@app.route('/gems')
@login_required
def gems():
    return render_template('gems.html')

@app.route('/chat')
@login_required
def chat():
    history = ChatHistory.query.filter_by(
        user_id=session['user_id'], page='chat'
    ).order_by(ChatHistory.timestamp.asc()).all()
    return render_template('chat.html', history=history)

@app.route('/map')
@login_required
def map_view():
    return render_template('map.html')

@app.route('/profile')
@login_required
def profile():
    user = User.query.get(session['user_id'])
    all_chats = ChatHistory.query.filter_by(
        user_id=session['user_id']
    ).order_by(ChatHistory.timestamp.desc()).limit(50).all()
    return render_template('profile.html', user=user, chats=all_chats)

# ── API endpoints ─────────────────────────────────────────────────────────────

@app.route('/api/chat', methods=['POST'])
@login_required
def api_chat():
    data    = request.json
    message = data.get('message', '').strip()
    city    = data.get('city', 'unknown city')
    if not message:
        return jsonify({'error': 'Empty message'}), 400

    prompt = f"""You are LocalScout, an expert AI travel assistant.
The user is currently exploring: {city}

Answer as a knowledgeable local guide. Be concise, practical, and friendly.
Format your response with clear sections if needed.

User question: {message}"""

    reply = call_gemini(prompt)

    db.session.add(ChatHistory(user_id=session['user_id'], city=city,
                               role='user',      message=message, page='chat'))
    db.session.add(ChatHistory(user_id=session['user_id'], city=city,
                               role='assistant', message=reply,   page='chat'))
    db.session.commit()
    return jsonify({'reply': reply})

@app.route('/api/safety', methods=['POST'])
@login_required
def api_safety():
    data = request.json
    city = data.get('city', '').strip()
    if not city:
        return jsonify({'error': 'City required'}), 400

    prompt = f"""You are a travel safety expert for LocalScout.
Analyze safety for a tourist in: {city}

Provide a detailed JSON-style structured response covering:
1. Overall safety score (1-10)
2. Safe neighborhoods/areas to stay
3. Areas to avoid (dangerous zones)
4. Night safety tips
5. Common scams targeting tourists
6. Emergency numbers
7. General safety advice

Be specific, factual, and practical. Format clearly with headers."""

    reply = call_gemini(prompt)
    db.session.add(ChatHistory(user_id=session['user_id'], city=city,
                               role='assistant', message=reply, page='safety'))
    db.session.commit()
    return jsonify({'reply': reply})

@app.route('/api/budget', methods=['POST'])
@login_required
def api_budget():
    data   = request.json
    city   = data.get('city', '').strip()
    budget = data.get('budget', '50')
    days   = data.get('days', '1')
    if not city:
        return jsonify({'error': 'City required'}), 400

    prompt = f"""You are a budget travel expert for LocalScout.
Create a detailed budget travel plan for: {city}
Daily budget: ${budget} USD
Number of days: {days}

Include:
1. Accommodation options (cheapest to mid-range with prices)
2. Food plan (breakfast/lunch/dinner with cheap local options and prices)
3. Transport options (cheapest ways to get around)
4. Free or cheap attractions and activities
5. Money-saving tips specific to this city
6. Total estimated daily cost breakdown
7. Hidden costs to watch out for

Be specific with actual place names, prices, and practical tips."""

    reply = call_gemini(prompt)
    db.session.add(ChatHistory(user_id=session['user_id'], city=city,
                               role='assistant', message=reply, page='budget'))
    db.session.commit()
    return jsonify({'reply': reply})

@app.route('/api/gems', methods=['POST'])
@login_required
def api_gems():
    data = request.json
    city = data.get('city', '').strip()
    if not city:
        return jsonify({'error': 'City required'}), 400

    prompt = f"""You are a deeply knowledgeable local insider for LocalScout — not a tourist guide, but someone who has actually lived in {city} for years.

Your job is to reveal the kind of places and experiences that locals treasure but rarely share with outsiders. Avoid anything that appears on TripAdvisor's top 10 or in mainstream travel blogs.

For each recommendation, include:
- The exact name and neighborhood
- Why locals love it (not just what it is)
- The best time to go and what to order/do
- One insider tip that makes the visit better

Categories to cover:

🍵 HIDDEN CAFÉS & COFFEE SPOTS
Pick 2–3 spots with real character — hole-in-the-wall places, spots with a story, or cafés where creatives and locals actually hang out.

🍽️ UNDERRATED LOCAL RESTAURANTS
2–3 places serving authentic local cuisine that tourists walk past. Include a must-try dish and approximate price range.

🌅 SECRET VIEWPOINTS & SCENIC SPOTS
1–2 places with stunning views or atmosphere that aren't overrun with tourists. Explain exactly how to find them.

🛍️ LOCAL MARKETS & AUTHENTIC SHOPPING
1–2 markets or shops where you can find real local goods — not souvenirs made in China.

🎭 CULTURAL EXPERIENCES TOURISTS MISS
1–2 events, spaces, or traditions that give a genuine feel for local life (neighborhood festivals, community spaces, art collectives, etc.)

🌙 WHERE LOCALS ACTUALLY GO AT NIGHT
1–2 bars, spots, or evening activities that locals prefer over tourist nightlife strips.

🚗 NEARBY DAY TRIPS MOST TOURISTS SKIP
1 underrated destination within 1–2 hours that rewards the effort.

End with one short paragraph called "THE GOLDEN RULE" — the single most important piece of advice for experiencing {city} like a local.

Be specific. Be opinionated. If a place is worth going to, say why passionately. If there's a catch (cash only, hard to find, seasonal), mention it."""

    reply = call_gemini(prompt)
    db.session.add(ChatHistory(user_id=session['user_id'], city=city,
                               role='assistant', message=reply, page='gems'))
    db.session.commit()
    return jsonify({'reply': reply})


@app.route('/api/budget_structured', methods=['POST'])
@login_required
def api_budget_structured():
    """
    Receives a fully-formed prompt from the frontend and returns raw Gemini text.
    The frontend parses the JSON inside data.reply to build the clock-based timeline.
    """
    data = request.json
    city = data.get('city', '').strip()
    budget = data.get('budget', '50')
    days = data.get('days', '3')
    wake = data.get('wake', '08:00')
    prompt = data.get('prompt', '')

    if not city or not prompt:
        return jsonify({'error': 'city and prompt are required'}), 400

    reply = call_gemini(prompt)

    # Save a record to chat history
    db.session.add(ChatHistory(
        user_id=session['user_id'],
        city=city,
        role='user',
        message=f'[STRUCTURED BUDGET PLAN REQUEST] {days} days, ${budget}/day, wake {wake}',
        page='budget'
    ))
    db.session.add(ChatHistory(
        user_id=session['user_id'],
        city=city,
        role='assistant',
        message=reply,
        page='budget'
    ))
    db.session.commit()

    return jsonify({'reply': reply})


@app.route('/api/explore', methods=['POST'])
@login_required
def api_explore():
    data = request.json
    city = data.get('city', '').strip()
    if not city:
        return jsonify({'error': 'City required'}), 400

    prompt = f"""You are LocalScout, an AI travel guide.
Give a comprehensive overview of: {city} for a first-time visitor.

Cover:
1. Quick city overview (vibe, culture, best time to visit)
2. Top 5 must-see highlights
3. Safety level summary
4. Budget level (cheap/moderate/expensive city)
5. Getting around
6. Local customs and etiquette
7. One hidden gem to start with

Keep it engaging, practical, and inspiring."""

    reply = call_gemini(prompt)
    return jsonify({'reply': reply, 'city': city})

@app.route('/guide')
@login_required
def guide():
    return render_template('guide.html')

@app.route('/api/guide', methods=['POST'])
@login_required
def api_guide():
    data    = request.json
    city    = data.get('city', '').strip()
    topic   = data.get('topic', '').strip()   # 'landmarks', 'culture', 'history', or ''
    message = data.get('message', '').strip() # free-form question

    if not city:
        return jsonify({'error': 'City required'}), 400

    # Build prompt based on mode
    if topic == 'landmarks':
        prompt = f"""You are LocalScout's expert city guide.
Give a rich, detailed guide to the top landmarks and sights of {city}.

Cover:
1. The 5 most iconic landmarks (history, what to expect, best time to visit)
2. Lesser-known but unmissable sights
3. Practical tips (entry fees, opening hours, how to get there)
4. Best photo spots
5. How to plan a sightseeing day efficiently

Be specific, vivid, and practical. Use current knowledge where possible."""

    elif topic == 'culture':
        prompt = f"""You are LocalScout's expert city guide.
Give a deep, engaging overview of the culture and traditions of {city}.

Cover:
1. Core cultural values and local mindset
2. Traditions, customs, and etiquette tourists should know
3. Religion and its role in daily life
4. Arts, music, and creative scene
5. Local dress code and social norms
6. How locals spend their day (work/life rhythm)
7. Do's and don'ts for respectful travel

Be insightful and authentic."""

    elif topic == 'history':
        prompt = f"""You are LocalScout's expert city guide.
Tell the compelling history of {city} in a way that brings it alive for a traveler.

Cover:
1. Ancient or founding origins
2. Key historical turning points and eras
3. Famous historical figures connected to the city
4. How history shaped the city's architecture and layout today
5. Historical sites where travelers can feel this history firsthand
6. Interesting or surprising historical facts

Make it engaging — like a great documentary, not a textbook."""

    elif message:
        prompt = f"""You are LocalScout, an expert AI city guide with deep knowledge of {city}.
A traveler is asking you a question about this city. Answer thoroughly and helpfully.
If the question requires current/recent information (events, prices, openings), 
acknowledge your knowledge may have limits but give your best answer.

City: {city}
Question: {message}

Be concise but complete. Use bullet points or sections where it helps clarity."""

    else:
        return jsonify({'error': 'Provide a topic or message'}), 400

    reply = call_gemini(prompt)

    # Save to chat history
    label = topic if topic else 'guide'
    db.session.add(ChatHistory(
        user_id=session['user_id'], city=city,
        role='user',
        message=message if message else f'[{topic.upper()} guide request]',
        page='guide'
    ))
    db.session.add(ChatHistory(
        user_id=session['user_id'], city=city,
        role='assistant', message=reply, page='guide'
    ))
    db.session.commit()
    return jsonify({'reply': reply})

@app.route('/api/tts', methods=['POST'])
@login_required
def tts():
    data = request.get_json()
    text = data.get('text', '').strip()
    if not text:
        return jsonify({'error': 'No text provided.'}), 400

    if len(text) > 2000:
        text = text[:2000]

    # ── Try ElevenLabs first (premium voice) ──────────────────────────────────
    if ELEVENLABS_API_KEY:
        try:
            url = f'https://api.elevenlabs.io/v1/text-to-speech/{ELEVENLABS_VOICE_ID}'
            headers = {
                'xi-api-key': ELEVENLABS_API_KEY,
                'Content-Type': 'application/json'
            }
            payload = {
                'text': text,
                'model_id': 'eleven_multilingual_v2',
                'voice_settings': {'stability': 0.5, 'similarity_boost': 0.75}
            }
            resp = requests.post(url, json=payload, headers=headers, timeout=60)
            if resp.status_code == 200:
                return Response(resp.content, mimetype='audio/mpeg')
            print(f'ElevenLabs error: {resp.status_code} {resp.text}')
            # Fall through to gTTS if ElevenLabs fails
        except Exception as e:
            print(f'ElevenLabs exception: {e}')
            # Fall through to gTTS

    # ── Fallback: gTTS (free, no API key needed) ──────────────────────────────
    try:
        tts_obj = gTTS(text=text, lang='en', slow=False)
        buf = io.BytesIO()
        tts_obj.write_to_fp(buf)
        buf.seek(0)
        return Response(buf.read(), mimetype='audio/mpeg')
    except Exception as e:
        print(f'gTTS error: {e}')
        return jsonify({'error': 'Text-to-speech failed. Check server logs.'}), 500

# ── Init ──────────────────────────────────────────────────────────────────────

with app.app_context():
    db.create_all()

# In app.py, change the last line to:
if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port)