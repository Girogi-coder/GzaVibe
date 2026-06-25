from flask import Flask, render_template, request, jsonify, session, redirect, url_for, flash
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime
import google.generativeai as genai
import os
from functools import wraps
from dotenv import load_dotenv

load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), '.env'))
print("KEY1 =", os.environ.get('GEMINI_KEY_1', 'NOT FOUND'))# Auto-loads .env file from project root

app = Flask(__name__)
app.config['SECRET_KEY'] = 'localscout-secret-key-change-in-production'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///localscout.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)

# ── Models ────────────────────────────────────────────────────────────────────

class User(db.Model):
    id          = db.Column(db.Integer, primary_key=True)
    name        = db.Column(db.String(100), nullable=False)
    email       = db.Column(db.String(150), unique=True, nullable=False)
    password    = db.Column(db.String(200), nullable=False)
    created_at  = db.Column(db.DateTime, default=datetime.utcnow)
    chats       = db.relationship('ChatHistory', backref='user', lazy=True)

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

    prompt = f"""You are a local insider guide for LocalScout.
Reveal the hidden gems of: {city}

Share authentic, non-touristy discoveries:
1. Hidden cafes & coffee spots (with what makes them special)
2. Underrated local restaurants (with must-try dishes)
3. Secret viewpoints or scenic spots
4. Local markets and authentic shopping
5. Cultural experiences tourists miss
6. Nightlife locals actually go to
7. Day trips or nearby gems most tourists skip
8. Best times to visit each spot

Be specific with names, neighborhoods, and insider tips. Avoid tourist traps."""

    reply = call_gemini(prompt)
    db.session.add(ChatHistory(user_id=session['user_id'], city=city,
                               role='assistant', message=reply, page='gems'))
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

# ── Init ──────────────────────────────────────────────────────────────────────

with app.app_context():
    db.create_all()

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port)


# hbjshbjjvj
# uygfujwegf