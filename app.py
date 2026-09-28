import requests
from flask import Flask, render_template, request, jsonify, session, redirect, url_for, flash,  Response, stream_with_context
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, timedelta, time, timezone
import google.genai as genai
import io
import os
from gtts import gTTS
from functools import wraps
from dotenv import load_dotenv
import sendgrid
from sendgrid.helpers.mail import Mail as SGMail
import secrets
from flask_migrate import Migrate
from bs4 import BeautifulSoup
import re
import json
import smtplib
from email.mime.text import MIMEText
import time as time_module
import itertools
import uuid
from markupsafe import escape
from sqlalchemy import func


load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), '.env'))


app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'change-me-in-production')
app.config['SQLALCHEMY_DATABASE_URI'] = os.environ.get('DATABASE_URL')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
# Without this, pooled connections that go stale/idle (common on Render's
# Postgres) get handed back out as-is and fail with errors like
# "SSL error: decryption failed or bad record mac" on the next query.
# pool_pre_ping tests each connection before use and transparently
# reconnects if it's dead; pool_recycle forces connections to be replaced
# before they get old enough to be dropped by the server/proxy.
app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {
    'pool_pre_ping': True,
    'pool_recycle': 280,
}

db = SQLAlchemy(app)
migrate = Migrate(app, db)


ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY", "")
ELEVENLABS_VOICE_ID = "pNInz6obpgDQGcFmaJgB"

def _utcnow():
    """Timezone-aware replacement for the deprecated datetime.utcnow(),
    returned as a naive datetime so it stays consistent with the rest of
    the app's existing (naive) DateTime columns."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


PLAN_RANK = {'free': 0, 'premium': 1, 'premium_plus': 2}

VALID_PLANS = {'free', 'premium', 'premium_plus'}
PAID_PLANS  = {'premium', 'premium_plus'}






def has_plan(required: str) -> bool:
    """Check if the logged-in user has at least the required plan."""
    user_plan = session.get('plan', 'free')
    return PLAN_RANK.get(user_plan, 0) >= PLAN_RANK.get(required, 0)


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            flash('Please sign in first.', 'error')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated


def remember_plan():
    """Store ?plan=... in the session so it survives the login/register POST."""
    plan = request.args.get('plan')
    if plan in VALID_PLANS:
        session['selected_plan'] = plan


@app.context_processor
def inject_cache_buster():
    def versioned_static(filename):
        filepath = os.path.join(app.static_folder, filename)
        try:
            v = int(os.path.getmtime(filepath))
        except OSError:
            v = 0
        return url_for('static', filename=filename) + f'?v={v}'
    return dict(versioned_static=versioned_static)


# ── Models ────────────────────────────────────────────────────────────────────

class Place(db.Model):
    __tablename__ = 'places'

    id          = db.Column(db.Integer, primary_key=True)
    name        = db.Column(db.String(200), nullable=False)
    city        = db.Column(db.String(100), nullable=False, index=True)
    category    = db.Column(db.String(100))
    address     = db.Column(db.String(300))
    description = db.Column(db.Text)
    rating      = db.Column(db.Float)
    lat         = db.Column(db.Float)
    lng         = db.Column(db.Float)

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'city': self.city,
            'category': self.category,
            'address': self.address,
            'description': self.description,
            'rating': self.rating,
            'lat': self.lat,
            'lng': self.lng,
        }


class User(db.Model):
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # ── Subscription fields (add these) ──────────────────────────────────────
    plan = db.Column(db.String(20), default='free')
    # values: 'free' | 'premium' | 'premium_plus'

    plan_expires_at = db.Column(db.DateTime, nullable=True)
    stripe_customer_id = db.Column(db.String(100), nullable=True)
    stripe_subscription_id = db.Column(db.String(100), nullable=True)


class PasswordResetToken(db.Model):
    id         = db.Column(db.Integer, primary_key=True)
    user_id    = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    token      = db.Column(db.String(100), unique=True, nullable=False)
    expires_at = db.Column(db.DateTime, nullable=False)
    used       = db.Column(db.Boolean, default=False)

    user = db.relationship('User', backref='reset_tokens')

    @property
    def is_valid(self):
        return not self.used and datetime.utcnow() < self.expires_at


class ChatHistory(db.Model):
    __tablename__ = 'chat_history'

    id        = db.Column(db.Integer, primary_key=True)
    user_id   = db.Column('user_id', db.Integer, db.ForeignKey('users.id'), nullable=False)
    city      = db.Column(db.String(100))
    role      = db.Column(db.String(10))
    message   = db.Column(db.Text, nullable=False)
    page      = db.Column(db.String(50))
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)


class UserPreferenceProfile(db.Model):
    """Cached AI-generated analysis of a user's habits/preferences,
    derived from their existing ChatHistory activity (guide questions,
    budget requests, hidden-gem searches). Regenerated by
    generate_user_preference_profile() whenever new activity appears;
    this table just avoids re-calling the AI on every page load."""
    __tablename__ = 'user_preference_profiles'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, unique=True)
    status = db.Column(db.String(20), default='insufficient_data')  # 'ok' | 'insufficient_data' | 'error'
    profile_json = db.Column(db.Text)          # JSON string of the AI's structured analysis
    based_on_message_count = db.Column(db.Integer, default=0)  # ChatHistory row count used, for staleness checks
    generated_at = db.Column(db.DateTime, default=_utcnow)

    user = db.relationship('User', backref=db.backref('preference_profile', uselist=False))


class ManualPreferenceNote(db.Model):
    """A preference/insight the user typed in themselves (e.g. 'I don't eat
    seafood'), separate from anything the AI infers from behavior. Shown
    alongside the AI analysis and fed into its prompt as an explicit,
    ground-truth signal."""
    __tablename__ = 'manual_preference_notes'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    note = db.Column(db.String(500), nullable=False)
    created_at = db.Column(db.DateTime, default=_utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'note': self.note,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class Location(db.Model):
    __tablename__ = 'locations'
    __table_args__ = {'extend_existing': True}

    id          = db.Column(db.Integer, primary_key=True)
    name        = db.Column(db.String(120), nullable=False)
    description = db.Column(db.Text)
    history     = db.Column(db.Text)
    latitude    = db.Column(db.Float, nullable=False)
    longitude   = db.Column(db.Float, nullable=False)
    category    = db.Column(db.String(80))
    city        = db.Column(db.String(100), index=True)
    created_at  = db.Column(db.DateTime, default=datetime.utcnow)
    user_id     = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)


class Settlement(db.Model):
    __tablename__ = 'settlements'

    id         = db.Column(db.Integer, primary_key=True)
    name       = db.Column(db.String(150), nullable=False, index=True)
    type       = db.Column(db.String(20), nullable=False)  # 'village' | 'town' | 'city'
    region     = db.Column(db.String(150))
    country    = db.Column(db.String(100), default='Georgia')
    latitude   = db.Column(db.Float)
    longitude  = db.Column(db.Float)
    population = db.Column(db.Integer)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    gems = db.relationship('HiddenGem', backref='settlement', cascade='all, delete-orphan')

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'type': self.type,
            'region': self.region,
            'country': self.country,
            'latitude': self.latitude,
            'longitude': self.longitude,
            'population': self.population,
        }


class HiddenGem(db.Model):
    __tablename__ = 'hidden_gems'

    id            = db.Column(db.Integer, primary_key=True)
    settlement_id = db.Column(db.Integer, db.ForeignKey('settlements.id'), nullable=False, index=True)
    name          = db.Column(db.String(200), nullable=False)
    category      = db.Column(db.String(100), index=True)
    description   = db.Column(db.Text)
    history       = db.Column(db.Text)
    latitude      = db.Column(db.Float)
    longitude     = db.Column(db.Float)
    rating        = db.Column(db.Numeric(2, 1))
    image_url     = db.Column(db.String(500))
    created_at    = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'settlement_id': self.settlement_id,
            'name': self.name,
            'category': self.category,
            'description': self.description,
            'history': self.history,
            'latitude': self.latitude,
            'longitude': self.longitude,
            'rating': float(self.rating) if self.rating is not None else None,
            'image_url': self.image_url,
        }


class AppUser(db.Model):
    __tablename__ = 'app_users'

    id            = db.Column(db.Integer, primary_key=True)
    username      = db.Column(db.String(50), unique=True, nullable=False, index=True)
    email         = db.Column(db.String(255), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    created_at    = db.Column(db.DateTime, default=datetime.utcnow)
    last_login    = db.Column(db.DateTime, nullable=True)

    def set_password(self, plain_password):
        from werkzeug.security import generate_password_hash
        self.password_hash = generate_password_hash(plain_password)

    def check_password(self, plain_password):
        from werkzeug.security import check_password_hash
        return check_password_hash(self.password_hash, plain_password)

    def to_dict(self):
        return {
            'id': self.id,
            'username': self.username,
            'email': self.email,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


# ── Gemini key failover ────────────────────────────────────────────────────────

GEMINI_KEYS = [(k, v) for k, v in sorted(os.environ.items()) if k.startswith('GEMINI_KEY_') and v]
# GEMINI_KEYS is now a list of (name, value) tuples, e.g. [("GEMINI_KEY_1", "abc..."), ...]

_key_cycle_start = itertools.count()  # simple rotating offset across calls

def _classify_error(e: Exception) -> str:
    s = str(e)
    if '429' in s or 'RESOURCE_EXHAUSTED' in s:
        return 'quota_exceeded'
    if '503' in s or 'UNAVAILABLE' in s:
        return 'unavailable'
    if '401' in s or '403' in s or 'PERMISSION_DENIED' in s or 'API_KEY_INVALID' in s:
        return 'auth_error'
    return 'unknown_error'

def _ordered_keys():
    """Rotate the starting key each call so load spreads across all keys
    instead of always hammering key_1 first."""
    if not GEMINI_KEYS:
        return []
    offset = next(_key_cycle_start) % len(GEMINI_KEYS)
    return GEMINI_KEYS[offset:] + GEMINI_KEYS[:offset]

def call_gemini(prompt: str, max_retries_per_key: int = 2, max_total_seconds: float = 15.0) -> str:
    if len(prompt) > 8000:
        prompt = prompt[:8000]

    start = time_module.monotonic()

    for key_name, key_value in _ordered_keys():
        if time_module.monotonic() - start > max_total_seconds:
            print(f'[Gemini] Aborting: exceeded {max_total_seconds}s time budget before trying {key_name}')
            break

        for attempt in range(max_retries_per_key):
            try:
                client = genai.Client(api_key=key_value)
                response = client.models.generate_content(
                    model='gemini-2.5-flash',
                    contents=prompt
                )
                print(f'[Gemini] {key_name} SUCCESS (attempt {attempt+1})')
                return response.text

            except Exception as e:
                error_type = _classify_error(e)
                print(f'[Gemini] {key_name} FAILED (attempt {attempt+1}) type={error_type} error={e}')

                if error_type == 'unavailable' and attempt < max_retries_per_key - 1:
                    time_module.sleep(2 ** attempt)
                    continue
                # quota_exceeded, auth_error, unknown_error, or out of retries -> next key
                break

    print('[Gemini] All keys exhausted')
    return "All API keys exhausted or unavailable. Please try again later."


# ── Helpers ───────────────────────────────────────────────────────────────────

def get_city_places(city):
    """Return list of place dicts for a city from the SQLite Location table."""
    try:
        results = Location.query.filter(Location.city.ilike(city)).all()
    except Exception as e:
        print(f'[get_city_places] DB query failed: {e}')
        return []

    places = []
    for p in results:
        places.append({
            'name':     p.name,
            'category': p.category,
            'history':  p.history or p.description or '',
            'lat':      float(p.latitude)  if p.latitude  is not None else 0.0,
            'lng':      float(p.longitude) if p.longitude is not None else 0.0,
        })
    return places


def check_local_db(place_name):
    """Check SQLite Location table for a matching place."""
    try:
        result = Location.query.filter(
            Location.name.ilike(f'%{place_name}%'),
            Location.history.isnot(None)
        ).first()
        if result:
            return {'name': result.name, 'category': result.category, 'history': result.history}
    except Exception as e:
        print(f'[check_local_db] Error: {e}')
    return None

def search_hidden_gems_web(city):
    """Basic web scraping fallback: search DuckDuckGo HTML results for hidden gems."""
    try:
        query = f"hidden gems in {city} local secrets"
        resp = requests.get(
            "https://html.duckduckgo.com/html/",
            params={"q": query},
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=8
        )
        soup = BeautifulSoup(resp.text, "html.parser")
        results = []
        for link in soup.select(".result__a")[:5]:
            title = link.get_text(strip=True)
            href = link.get("href")
            snippet_tag = link.find_parent(class_="result").select_one(".result__snippet")
            snippet = snippet_tag.get_text(strip=True) if snippet_tag else ""
            results.append({"title": title, "url": href, "snippet": snippet})
        return results
    except Exception as e:
        print(f'[search_hidden_gems_web] error: {e}')
        return []

def generate_hidden_gems_with_ai(city_name):
    """Ask Gemini for a JSON array of hidden gems. Returns a list of dicts, or None on failure."""
    prompt = f"""You are a local travel expert. Give me 8 hidden gems for "{city_name}" that tourists usually miss.
Return ONLY a JSON array, no markdown, no extra text. Each item must have:
- "name": place name (string)
- "category": one of: Historical, Nature, Museum, Landmark, Market, Culture, Attraction, Café, Restaurant, Viewpoint, Nightlife, Park
- "history": 2-3 sentence description of the place and why locals love it (string)

Example:
[{{"name":"Example Place","category":"Culture","history":"Description here."}}]"""

    raw = call_gemini(prompt)
    clean = re.sub(r'```json|```', '', raw).strip()

    try:
        gems = json.loads(clean)
        if isinstance(gems, list):
            return gems
    except json.JSONDecodeError:
        pass

    return None


def search_hidden_gems(city_name):
    """
    Search for hidden gems in a city, in this priority order:
    1. Our database (settlements + hidden_gems tables)
    2. AI generation (Gemini)
    3. Web search fallback
    Returns a dict: {'source': 'database'|'ai'|'websearch', 'gems': [...]}
    """
    # 1. Check our database first
    settlement = Settlement.query.filter(Settlement.name.ilike(city_name)).first()
    if settlement:
        gems = HiddenGem.query.filter_by(settlement_id=settlement.id).all()
        if gems:
            gem_list = []
            for g in gems:
                gem_list.append({
                    'name': g.name,
                    'category': g.category,
                    'description': g.description or '',
                    'history': g.history or '',
                    'latitude': g.latitude,
                    'longitude': g.longitude,
                    'rating': float(g.rating) if g.rating is not None else None,
                    'image_url': g.image_url,
                })
            return {'source': 'database', 'gems': gem_list}

    # 2. Not in database (or settlement exists with no gems yet) -> try AI generation
    ai_gems = generate_hidden_gems_with_ai(city_name)
    if ai_gems:
        return {'source': 'ai', 'gems': ai_gems}

    # 3. AI failed or returned nothing -> fall back to web search
    web_gems = search_hidden_gems_web(city_name)
    return {'source': 'websearch', 'gems': web_gems}


# ── AI Habit & Preference Analysis ──────────────────────────────────────────
# Reuses the existing Gemini integration (call_gemini) and the existing
# ChatHistory table (guide questions, budget/quickplan requests, hidden-gem
# searches) — no new AI provider and no new activity-tracking table.

MIN_MESSAGES_FOR_ANALYSIS = 6   # need at least this many logged interactions
MIN_CITIES_FOR_ANALYSIS = 1     # and at least one city of interest


def _build_activity_summary(user_id):
    """Pull the user's existing ChatHistory rows and turn them into a compact,
    factual summary for the AI prompt. Returns (summary_text, total_count, city_count)."""
    rows = ChatHistory.query.filter_by(user_id=user_id).order_by(ChatHistory.timestamp.asc()).all()
    total_count = len(rows)

    if total_count == 0:
        return '', 0, 0

    city_counts = {}
    page_counts = {}
    budget_mentions = []      # raw "$X/day" style strings the user actually requested
    free_form_questions = []  # real questions typed by the user (page='guide', not an auto-generated tag)

    for r in rows:
        if r.city:
            city_counts[r.city] = city_counts.get(r.city, 0) + 1
        if r.page:
            page_counts[r.page] = page_counts.get(r.page, 0) + 1

        if r.role == 'user' and r.message:
            msg = r.message.strip()
            if r.page == 'guide' and not msg.startswith('['):
                free_form_questions.append((r.city, msg[:200]))
            elif msg.startswith('[') and ('BUDGET' in msg or 'QUICK' in msg):
                budget_mentions.append(msg[:200])

    city_counts_sorted = sorted(city_counts.items(), key=lambda x: x[1], reverse=True)

    lines = []
    lines.append(f"Total logged interactions: {total_count}")
    lines.append("Cities the user has asked about (city: number of messages):")
    for city, count in city_counts_sorted:
        lines.append(f"- {city}: {count}")

    lines.append("Feature usage counts (which parts of the app the user engages with):")
    for page, count in sorted(page_counts.items(), key=lambda x: x[1], reverse=True):
        lines.append(f"- {page}: {count}")

    if budget_mentions:
        lines.append("Budget/spending levels the user has actually requested:")
        for b in budget_mentions[-15:]:
            lines.append(f"- {b}")

    if free_form_questions:
        lines.append("Actual free-form questions the user has typed (most recent last):")
        for city, q in free_form_questions[-25:]:
            city_part = f"[{city}] " if city else ""
            lines.append(f"- {city_part}{q}")

    return '\n'.join(lines), total_count, len(city_counts)


def generate_user_preference_profile(user_id, force=False):
    """Return a cached or freshly-generated AI analysis of the user's travel
    habits/preferences, based on their real ChatHistory activity plus any
    notes they've typed in manually. Regenerates automatically once new
    activity has accumulated since the last run, or whenever force=True
    (used right after a manual note is added/removed). Never invents data:
    if there isn't enough activity yet, it returns status='insufficient_data'
    instead of guessing."""
    summary_text, total_count, city_count = _build_activity_summary(user_id)
    manual_notes = ManualPreferenceNote.query.filter_by(user_id=user_id).order_by(ManualPreferenceNote.created_at.asc()).all()

    cached = UserPreferenceProfile.query.filter_by(user_id=user_id).first()
    if cached and not force and cached.based_on_message_count == total_count:
        return {
            'status': cached.status,
            'profile': json.loads(cached.profile_json) if cached.profile_json else None,
            'generated_at': cached.generated_at.isoformat() if cached.generated_at else None,
            'based_on_message_count': cached.based_on_message_count,
        }

    has_enough_activity = total_count >= MIN_MESSAGES_FOR_ANALYSIS and city_count >= MIN_CITIES_FOR_ANALYSIS
    if not has_enough_activity and not manual_notes:
        result = {
            'status': 'insufficient_data',
            'profile': None,
            'generated_at': _utcnow().isoformat(),
            'based_on_message_count': total_count,
        }
        _save_preference_profile(user_id, result)
        return result

    manual_notes_block = ''
    if manual_notes:
        manual_notes_block = "\nThe user has also typed the following preference notes about themselves directly — treat these as ground-truth explicit preferences, not inferred behavior:\n"
        manual_notes_block += '\n'.join(f'- {n.note}' for n in manual_notes)

    prompt = f"""You are analyzing ONE user's real activity in a Georgia (the country) travel app called GzaVibe, to identify genuine patterns in their travel preferences and habits.

Here is the user's actual, factual activity data. Do not use any information beyond what is listed here — do not invent cities, dishes, activities, or preferences that are not supported by this data.

{summary_text if summary_text else "The user has no logged chat activity yet."}
{manual_notes_block}

Based ONLY on the data above, produce a JSON object (and nothing else — no markdown fences, no commentary) with this exact shape:
{{
  "summary": "2-3 sentence plain-language summary of this user's travel personality, written directly to the user (\\"you tend to...\\")",
  "explicit_preferences": ["preferences the user directly stated in their own words — include the manually-typed notes here, closely paraphrased"],
  "strong_patterns": ["clear, repeated behavioral patterns backed by multiple data points (e.g. frequently asks about a specific city, consistently requests low/high budgets, repeatedly asks about a topic like nightlife or history)"],
  "weak_patterns": ["patterns that are only weakly suggested or based on very little data — be honest that these are tentative"],
  "preferred_destinations": ["cities the user shows real, repeated interest in"],
  "travel_style": "one short phrase describing budget level / pace, only if the data actually supports a conclusion, otherwise an empty string",
  "interests": ["topics/interests the data actually supports, e.g. history, culture, hidden gems, nightlife, budget travel"]
}}

Rules:
- If a category has no supporting evidence, return an empty array for it — never fabricate entries.
- Distinguish clearly between something the user explicitly said (including manually-typed notes) versus something you inferred from repeated behavior.
- Do not mention sensitive personal characteristics (health, religion, etc.) even if you could speculate about them.
- Output valid JSON only."""

    raw = call_gemini(prompt)
    cleaned = re.sub(r'```json|```', '', raw).strip()

    try:
        parsed = json.loads(cleaned)
        result = {
            'status': 'ok',
            'profile': parsed,
            'generated_at': _utcnow().isoformat(),
            'based_on_message_count': total_count,
        }
    except json.JSONDecodeError:
        result = {
            'status': 'error',
            'profile': None,
            'generated_at': _utcnow().isoformat(),
            'based_on_message_count': total_count,
        }

    _save_preference_profile(user_id, result)
    return result


def _save_preference_profile(user_id, result):
    cached = UserPreferenceProfile.query.filter_by(user_id=user_id).first()
    if cached is None:
        cached = UserPreferenceProfile(user_id=user_id)
        db.session.add(cached)

    cached.status = result['status']
    cached.profile_json = json.dumps(result['profile']) if result['profile'] is not None else None
    cached.based_on_message_count = result['based_on_message_count']
    cached.generated_at = _utcnow()
    db.session.commit()


# ── Auth routes ────────────────────────────────────────────────────────────────

@app.route('/')
def index():
    if 'user_id' in session:
        return redirect(url_for('home'))
    return redirect(url_for('login'))


@app.route('/login', methods=['GET', 'POST'])
def login():
    remember_plan()
    # Already logged in and just clicked a plan button
    if 'user_id' in session and session.get('selected_plan'):
        return redirect(url_for('after_auth'))

    if request.method == 'POST':
        email    = request.form.get('email', '').strip()
        password = request.form.get('password', '')
        user = User.query.filter_by(email=email).first()
        if user and check_password_hash(user.password, password):
            session['user_id']   = user.id
            session['user_name'] = user.name
            session['plan']      = user.plan or 'free'
            return redirect(url_for('after_auth'))
        flash('Invalid email or password.', 'error')

    return render_template('login.html')


@app.route('/register', methods=['GET', 'POST'])
def register():
    remember_plan()
    if 'user_id' in session and session.get('selected_plan'):
        return redirect(url_for('after_auth'))

    if request.method == 'POST':
        name     = request.form.get('name', '').strip()
        email    = request.form.get('email', '').strip()
        password = request.form.get('password', '')

        if not name or not email or not password:
            flash('Name, email, and password are all required.', 'error')
        elif len(password) < 8:
            flash('Password must be at least 8 characters.', 'error')
        elif User.query.filter_by(email=email).first():
            flash('Email already registered.', 'error')
        else:
            user = User(name=name, email=email,
                        password=generate_password_hash(password),
                        plan='free')          # everyone starts on Free
            db.session.add(user)
            db.session.commit()
            session['user_id']   = user.id
            session['user_name'] = user.name
            session['plan']      = user.plan
            return redirect(url_for('after_auth'))

    return render_template('register.html')


@app.route('/after-auth')
@login_required
def after_auth():
    """Send the user where their chosen plan says to go."""
    plan = session.pop('selected_plan', None)
    if plan in PAID_PLANS:
        return redirect(url_for('checkout', plan=plan))   # -> /checkout?plan=premium
    return redirect(url_for('home'))                      # free plan or no plan chosen


@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))


# ── Password reset ─────────────────────────────────────────────────────────────

def send_verification_email(to_email, code):
    msg = MIMEText(f"Your GzaVibe verification code is: {code}\nIt expires in 10 minutes.")
    msg['Subject'] = 'Your Verification Code'
    msg['From'] = os.environ['GMAIL_ADDRESS']
    msg['To'] = to_email

    with smtplib.SMTP('smtp.gmail.com', 587) as server:
        server.starttls()
        server.login(os.environ['GMAIL_ADDRESS'], os.environ['GMAIL_APP_PASSWORD'])
        server.send_message(msg)


@app.route('/forgot-password', methods=['GET', 'POST'])
def forgot_password():
    if request.method == 'POST':
        email = request.form.get('email', '').strip()
        user  = User.query.filter_by(email=email).first()

        if user:
            try:
                # Invalidate any older unused tokens
                PasswordResetToken.query.filter_by(
                    user_id=user.id, used=False
                ).update({'used': True})
                db.session.commit()

                token   = secrets.token_urlsafe(32)
                expires = datetime.utcnow() + timedelta(hours=1)
                prt     = PasswordResetToken(user_id=user.id, token=token, expires_at=expires)
                db.session.add(prt)
                db.session.commit()

                reset_url = url_for('reset_password', token=token, _external=True)
                safe_name = escape(user.name)     # avoid HTML injection in the email

                html_content = f"""
                <div style="font-family:sans-serif;max-width:480px;margin:auto">
                  <h2 style="color:#2d6a4f">🧭 GzaVibe</h2>
                  <p>Hi <strong>{safe_name}</strong>,</p>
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

                sg_msg = SGMail(
                    from_email=os.getenv('MAIL_DEFAULT_SENDER'),
                    to_emails=user.email,
                    subject='GzaVibe – Reset Your Password',
                    html_content=html_content
                )
                sg = sendgrid.SendGridAPIClient(api_key=os.getenv('SENDGRID_API_KEY'))
                sg_response = sg.send(sg_msg)
                print(f'[SendGrid] Reset email sent, status: {sg_response.status_code}')

            except Exception as e:
                db.session.rollback()
                print(f'[SendGrid] Error: {e}')
                flash('Could not send reset email. Please try again later.', 'error')
                return redirect(url_for('forgot_password'))

        # Same message whether or not the email exists (prevents account enumeration)
        flash('If that email is registered, a reset link has been sent.', 'info')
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


# ── Page routes ───────────────────────────────────────────────────────────────
@app.route('/home')
@login_required
def home():
    return render_template('home.html', name=session.get('user_name'))


@app.route('/budget')
@login_required
def budget():
    return render_template('budget.html')


@app.route('/gems')
@login_required
def gems():
    return render_template('gems.html')


@app.route('/map')
@login_required
def map_view():
    return render_template('map.html')


@app.route('/guide')
@login_required
def guide():
    return render_template('guide.html')


@app.route('/profile')
@login_required
def profile():
    user = db.session.get(User, session['user_id'])
    all_chats = ChatHistory.query.filter_by(
        user_id=session['user_id']
    ).order_by(ChatHistory.timestamp.desc()).limit(50).all()
    return render_template('profile.html', user=user, chats=all_chats)


# ── API endpoints ─────────────────────────────────────────────────────────────

@app.route('/api/history/cities')
@login_required
def api_history_cities():
    rows = db.session.query(
        ChatHistory.city,
        db.func.count(ChatHistory.id)
    ).filter_by(
        user_id=session['user_id']
    ).filter(
        ChatHistory.city.isnot(None), ChatHistory.city != ''
    ).group_by(ChatHistory.city).all()

    cities = [{'city': c, 'count': n} for c, n in rows]
    cities.sort(key=lambda x: x['count'], reverse=True)
    return jsonify({'cities': cities})


@app.route('/api/history/city/<city>')
@login_required
def api_history_city(city):
    msgs = ChatHistory.query.filter_by(
        user_id=session['user_id'], city=city, page='guide'
    ).order_by(ChatHistory.timestamp.asc()).limit(100).all()

    return jsonify({
        'city': city,
        'messages': [
            {'role': m.role, 'message': m.message, 'timestamp': m.timestamp.isoformat()}
            for m in msgs
        ]
    })


@app.route('/api/history/city/<city>', methods=['DELETE'])
def delete_city_history(city):
    try:
        n = ChatHistory.query.filter(
            func.lower(ChatHistory.city) == city.lower()
        ).delete(synchronize_session=False)
        db.session.commit()
        return jsonify({'ok': True, 'deleted': n})
    except Exception as e:
        db.session.rollback()
        app.logger.exception("delete city history failed")
        return jsonify({'ok': False, 'error': str(e)}), 500


@app.route('/api/history/cities', methods=['DELETE'])
def delete_all_history():
    try:
        n = ChatHistory.query.delete()
        db.session.commit()
        return jsonify({'ok': True, 'deleted': n})
    except Exception as e:
        db.session.rollback()
        app.logger.exception("delete all history failed")
        return jsonify({'ok': False, 'error': str(e)}), 500


@app.route('/api/preferences')
@login_required
def api_preferences():
    """AI-generated travel habit/preference analysis, based on the user's
    existing ChatHistory activity plus any manually-typed notes. Cached
    until new activity accumulates; pass ?refresh=1 to force regeneration."""
    force = request.args.get('refresh') == '1'
    try:
        result = generate_user_preference_profile(session['user_id'], force=force)
        notes = ManualPreferenceNote.query.filter_by(
            user_id=session['user_id']
        ).order_by(ManualPreferenceNote.created_at.desc()).all()
        result['manual_notes'] = [n.to_dict() for n in notes]
        return jsonify(result)
    except Exception as e:
        app.logger.exception('preference analysis failed')
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/api/preferences/manual', methods=['POST'])
@login_required
def api_add_manual_preference():
    """Let the user type in their own preference/insight directly, rather
    than waiting for the AI to infer it from behavior."""
    data = request.json or {}
    note = data.get('note', '').strip()[:500]
    if not note:
        return jsonify({'error': 'Note text is required.'}), 400

    entry = ManualPreferenceNote(user_id=session['user_id'], note=note)
    db.session.add(entry)
    db.session.commit()
    return jsonify({'ok': True, 'note': entry.to_dict()})


@app.route('/api/preferences/manual/<int:note_id>', methods=['DELETE'])
@login_required
def api_delete_manual_preference(note_id):
    entry = ManualPreferenceNote.query.filter_by(
        id=note_id, user_id=session['user_id']
    ).first()
    if not entry:
        return jsonify({'error': 'Not found'}), 404

    db.session.delete(entry)
    db.session.commit()
    return jsonify({'ok': True})


# ── Existing multi-day routes (unchanged) ──────────────────────────────

@app.route('/api/budget', methods=['POST'])
@login_required
def api_budget():
    data   = request.json
    city   = data.get('city', '').strip()[:100]
    budget = data.get('budget', '50')
    days   = data.get('days', '1')
    if not city:
        return jsonify({'error': 'City required'}), 400

    prompt = f"""You are a budget travel expert for GzaVibe.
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
                               role='user',      message=f'[BUDGET REQUEST] {days} days, ${budget}/day', page='budget'))
    db.session.add(ChatHistory(user_id=session['user_id'], city=city,
                               role='assistant', message=reply, page='budget'))
    db.session.commit()
    return jsonify({'reply': reply})


@app.route('/api/budget_structured', methods=['POST'])
@login_required
def api_budget_structured():
    data   = request.json
    city   = data.get('city', '').strip()[:100]
    budget = data.get('budget', '50')
    days   = data.get('days', '3')
    wake   = data.get('wake', '08:00')
    prompt = data.get('prompt', '')

    if not city or not prompt:
        return jsonify({'error': 'city and prompt are required'}), 400

    reply = call_gemini(prompt)

    db.session.add(ChatHistory(
        user_id=session['user_id'], city=city,
        role='user',
        message=f'[STRUCTURED BUDGET PLAN REQUEST] {days} days, ${budget}/day, wake {wake}',
        page='budget'
    ))
    db.session.add(ChatHistory(
        user_id=session['user_id'], city=city,
        role='assistant', message=reply, page='budget'
    ))
    db.session.commit()
    return jsonify({'reply': reply})


# ── New Quick Hours routes ──────────────────────────────────────────────

@app.route('/api/quickplan', methods=['POST'])
@login_required
def api_quickplan():
    """Markdown fallback for a short, time-boxed plan (used if the
    structured JSON call in api_quickplan_structured fails to parse)."""
    data   = request.json
    city   = data.get('city', '').strip()[:100]
    budget = data.get('budget', '20')
    hours  = data.get('hours', '3')
    start  = data.get('start', '14:00')
    if not city:
        return jsonify({'error': 'City required'}), 400

    prompt = f"""You are a budget travel expert for GzaVibe.
Create a short, time-boxed plan for {hours} hours in {city}, starting at {start}.
Total budget for this outing: ${budget} USD.

Include:
1. 3-5 specific stops (walking or short-hop distance apart) with realistic timing
2. What to eat or drink if a meal/snack window falls in this timeframe
3. Cheapest way to get between stops
4. One quick money-saving tip
5. Total estimated cost for the outing

Be specific with actual place names and prices. Keep it realistic for the
time available — don't overpack it."""

    reply = call_gemini(prompt)
    db.session.add(ChatHistory(user_id=session['user_id'], city=city,
                               role='user', message=f'[QUICK PLAN REQUEST] {hours}h from {start}, ${budget}', page='budget'))
    db.session.add(ChatHistory(user_id=session['user_id'], city=city,
                               role='assistant', message=reply, page='budget'))
    db.session.commit()
    return jsonify({'reply': reply})


@app.route('/api/quickplan_structured', methods=['POST'])
@login_required
def api_quickplan_structured():
    """Structured JSON plan for a short (couple-of-hours) outing.
    Mirrors api_budget_structured but keyed on hours/start instead of
    days/wake."""
    data   = request.json
    city   = data.get('city', '').strip()[:100]
    budget = data.get('budget', '20')
    hours  = data.get('hours', '3')
    start  = data.get('start', '14:00')
    prompt = data.get('prompt', '')

    if not city or not prompt:
        return jsonify({'error': 'city and prompt are required'}), 400

    reply = call_gemini(prompt)

    db.session.add(ChatHistory(
        user_id=session['user_id'], city=city,
        role='user',
        message=f'[QUICK HOURS PLAN REQUEST] {hours}h starting {start}, ${budget} budget',
        page='budget'
    ))
    db.session.add(ChatHistory(
        user_id=session['user_id'], city=city,
        role='assistant', message=reply, page='budget'
    ))
    db.session.commit()
    return jsonify({'reply': reply})


@app.route('/api/gems', methods=['POST'])
@login_required
def api_gems():
    data = request.json
    city = data.get('city', '').strip()[:100]
    if not city:
        return jsonify({'error': 'City required'}), 400

    result = search_hidden_gems(city)  # checks DB -> AI -> web fallback

    if result['source'] in ('database', 'ai'):
        return jsonify({'source': result['source'], 'places': result['gems']})

    # websearch fallback returns a different shape (title/url/snippet)
    return jsonify({'source': 'websearch', 'results': result['gems']})

    prompt = f"""You are a local travel expert. Give me 8 hidden gems for "{city}" that tourists usually miss.
Return ONLY a JSON array, no markdown, no extra text. Each item must have:
- "name": place name (string)
- "category": one of: Historical, Nature, Museum, Landmark, Market, Culture, Attraction, Café, Restaurant, Viewpoint, Nightlife, Park
- "history": 2-3 sentence description of the place and why locals love it (string)

Example:
[{{"name":"Example Place","category":"Culture","history":"Description here."}}]"""

    raw = call_gemini(prompt)
    clean = re.sub(r'```json|```', '', raw).strip()

    try:
        places_ai = json.loads(clean)
    except json.JSONDecodeError:
        # If JSON parsing fails, fall back to the detailed Gemini text response
        places_ai = None

    if places_ai:
        return jsonify({'source': 'ai', 'places': places_ai})

    # Final fallback — detailed long-form AI text response
    prompt_long = f"""You are a deeply knowledgeable local insider for GzaVibe — not a tourist guide, but someone who has actually lived in {city} for years.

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
1–2 events, spaces, or traditions that give a genuine feel for local life.

🌙 WHERE LOCALS ACTUALLY GO AT NIGHT
1–2 bars, spots, or evening activities that locals prefer over tourist nightlife strips.

🚗 NEARBY DAY TRIPS MOST TOURISTS SKIP
1 underrated destination within 1–2 hours that rewards the effort.

End with one short paragraph called "THE GOLDEN RULE" — the single most important piece of advice for experiencing {city} like a local.

Be specific. Be opinionated. If there's a catch (cash only, hard to find, seasonal), mention it."""

    reply = call_gemini(prompt_long)
    db.session.add(ChatHistory(
        user_id=session['user_id'], city=city,
        role='assistant', message=reply, page='gems'
    ))
    db.session.commit()
    web_results = search_hidden_gems_web(city)
    if web_results:
        reply += "\n\n---\n### 🔎 Also found on the web:\n"
        for r in web_results:
            reply += f"\n**[{r['title']}]({r['url']})**\n{r['snippet']}\n"
    db.session.add(ChatHistory(
        user_id=session['user_id'], city=city,
        role='assistant', message=reply, page='gems'
    ))
    db.session.commit()
    return jsonify({'reply': reply, 'source': 'gemini+web' if web_results else 'gemini'})


# --- Length control -------------------------------------------------------
# Maps the user's chosen length to a word-count target and how much depth
# the answer should go into. Keeping this as a dict makes it trivial to
# add a 4th tier later (e.g. "bullet") without touching the prompt logic.

LENGTH_SPECS = {
    'short': {
        'words': '50-100 words',
        'depth': 'Cover only the 2-3 most important points. Skip minor details.',
    },
    'medium': {
        'words': '200-250 words',
        'depth': 'Cover the main points with brief, useful detail on each.',
    },
    'long': {
        'words': '400-450 words',
        'depth': 'Cover every point below in full, with specific, practical detail.',
    },
}

# Shared style rules injected into every prompt so the model doesn't sound
# like a chatbot: no "as an AI" disclaimers, no hedging, no meta-commentary
# about being unable to browse the web, etc.
STYLE_RULES = """Style rules (follow strictly):
- Never mention that you are an AI, a language model, or GzaVibe's assistant persona breaking character.
- Never add disclaimers like "I don't have real-time data" or "please verify this information."
- Do not apologize or hedge. Write with the confidence of a local expert.
- Do not restate the question or the instructions back to the reader.
- Do not use meta-phrases like "In this guide" or "As requested."
- Write in plain, natural prose. Use short paragraphs or bullet points only where they genuinely aid clarity — don't force a rigid template.
- Stay strictly within the requested word count."""


def build_prompt(topic, city, length):
    spec = LENGTH_SPECS.get(length, LENGTH_SPECS['medium'])

    if topic == 'landmarks':
        return f"""You are GzaVibe's expert city guide, deeply familiar with {city}.

Write a guide to the top landmarks and sights of {city}.

Depending on space, touch on:
1. The most iconic landmarks (what to expect, best time to visit)
2. Lesser-known but unmissable sights
3. Practical tips (entry fees, opening hours, how to get there)
4. Best photo spots
5. How to plan a sightseeing day efficiently

{spec['depth']}
Target length: {spec['words']}.

{STYLE_RULES}"""

    if topic == 'culture':
        return f"""You are GzaVibe's expert city guide, deeply familiar with {city}.

Write an engaging overview of the culture and traditions of {city}.

Depending on space, touch on:
1. Core cultural values and local mindset
2. Traditions, customs, and etiquette travelers should know
3. Religion and its role in daily life
4. Arts, music, and the creative scene
5. Local dress code and social norms
6. How locals spend their day (work/life rhythm)
7. Do's and don'ts for respectful travel

{spec['depth']}
Target length: {spec['words']}.

{STYLE_RULES}"""

    if topic == 'history':
        return f"""You are GzaVibe's expert city guide, deeply familiar with {city}.

Tell the history of {city} in a way that brings it alive for a traveler — like a documentary, not a textbook.

Depending on space, touch on:
1. Ancient or founding origins
2. Key historical turning points and eras
3. Famous historical figures connected to the city
4. How history shaped the city's architecture and layout today
5. Historical sites where travelers can feel this history firsthand
6. Interesting or surprising historical facts

{spec['depth']}
Target length: {spec['words']}.

{STYLE_RULES}"""

    return None


def build_qa_prompt(city, message, length):
    spec = LENGTH_SPECS.get(length, LENGTH_SPECS['medium'])
    return f"""You are GzaVibe, an expert city guide with deep knowledge of {city}.

A traveler is asking:
"{message}"

Answer thoroughly but stay within the target length. Use bullet points or short sections only where they genuinely help clarity.

{spec['depth']}
Target length: {spec['words']}.

{STYLE_RULES}"""


@app.route('/api/guide', methods=['POST'])
@login_required
def api_guide():
    data    = request.json
    city    = data.get('city', '').strip()[:100]
    topic   = data.get('topic', '').strip()
    message = data.get('message', '').strip()[:2000]
    length  = data.get('length', 'medium').strip().lower()

    if length not in LENGTH_SPECS:
        length = 'medium'

    if not city:
        return jsonify({'error': 'City required'}), 400

    prompt = build_prompt(topic, city, length)

    if prompt is None and message:
        # Free-form Q&A — streamed, same as the old AI Chat page.
        user_id = session['user_id']

        db_result = check_local_db(message)
        if db_result:
            reply = f"📍 {db_result['name']} ({db_result['category']})\n\n{db_result['history']}"

            def generate_db():
                yield reply
                db.session.add(ChatHistory(user_id=user_id, city=city,
                                           role='user',      message=message, page='guide'))
                db.session.add(ChatHistory(user_id=user_id, city=city,
                                           role='assistant', message=reply,   page='guide'))
                db.session.commit()

            return Response(stream_with_context(generate_db()), mimetype='text/plain')

        qa_prompt = build_qa_prompt(city, message, length)


        def call_gemini_stream(prompt: str, max_retries_per_key: int = 2, max_total_seconds: float = 15.0):
            req_id = uuid.uuid4().hex[:8]
            if len(prompt) > 8000:
                prompt = prompt[:8000]

            start = time_module.monotonic()

            for key_name, key_value in _ordered_keys():
                if time_module.monotonic() - start > max_total_seconds:
                    print(f'[Gemini][{req_id}] Aborting stream: exceeded {max_total_seconds}s budget before {key_name}')
                    break

                for attempt in range(max_retries_per_key):
                    try:
                        client = genai.Client(api_key=key_value)
                        stream = client.models.generate_content_stream(model='gemini-2.5-flash', contents=prompt)
                        print(f'[Gemini][{req_id}] {key_name} STREAM STARTED (attempt {attempt + 1})')
                        for chunk in stream:
                            if chunk.text:
                                yield chunk.text
                        print(f'[Gemini][{req_id}] {key_name} STREAM COMPLETE')
                        return
                    except Exception as e:
                        error_type = _classify_error(e)
                        print(
                            f'[Gemini][{req_id}] {key_name} FAILED (attempt {attempt + 1}) type={error_type} error={e}')
                        if error_type == 'unavailable' and attempt < max_retries_per_key - 1:
                            time_module.sleep(2 ** attempt)
                            continue
                        break

            print(f'[Gemini][{req_id}] All keys exhausted (stream)')
            yield "All API keys exhausted or unavailable. Please try again later."



        def generate():
            full_reply = []
            for chunk in call_gemini_stream(qa_prompt):
                full_reply.append(chunk)
                yield chunk

            reply = ''.join(full_reply)
            db.session.add(ChatHistory(user_id=user_id, city=city,
                                       role='user',      message=message, page='guide'))
            db.session.add(ChatHistory(user_id=user_id, city=city,
                                       role='assistant', message=reply,   page='guide'))
            db.session.commit()

        return Response(stream_with_context(generate()), mimetype='text/plain')

    elif prompt is None:
        return jsonify({'error': 'Provide a topic or message'}), 400

    reply = call_gemini(prompt)
    db.session.add(ChatHistory(
        user_id=session['user_id'], city=city,
        role='user',
        message=message if message else f'[{topic.upper()} guide request, {length}]',
        page='guide'
    ))
    db.session.add(ChatHistory(
        user_id=session['user_id'], city=city,
        role='assistant', message=reply, page='guide'
    ))
    db.session.commit()
    return jsonify({'reply': reply})


@app.route('/api/locations', methods=['GET'])
@login_required
def api_locations():
    """Return all Location rows as JSON for the map."""
    try:
        rows = Location.query.filter(
            Location.latitude.isnot(None),
            Location.longitude.isnot(None),
            Location.latitude  != 0.0,
            Location.longitude != 0.0,
        ).all()
        places = [
            {
                'name':     r.name,
                'category': r.category,
                'history':  r.history or '',
                'lat':      r.latitude,
                'lng':      r.longitude,
            }
            for r in rows
        ]
        return jsonify({'places': places})
    except Exception as e:
        print(f'[api/locations] Error: {e}')
        return jsonify({'places': [], 'error': str(e)}), 500


@app.route('/api/clear_history', methods=['POST'])
@login_required
def api_clear_history():
    ChatHistory.query.filter_by(user_id=session['user_id']).delete()
    db.session.commit()
    return jsonify({'ok': True})


@app.route('/api/change_password', methods=['POST'])
@login_required
def api_change_password():
    data = request.json
    current = data.get('current_password', '')
    new_pw = data.get('new_password', '')

    if not current or not new_pw:
        return jsonify({'error': 'Both fields are required.'}), 400
    if len(new_pw) < 8:
        return jsonify({'error': 'Password must be at least 8 characters.'}), 400

    user = db.session.get(User, session['user_id'])
    if not check_password_hash(user.password, current):
        return jsonify({'error': 'Current password is incorrect.'}), 403

    user.password = generate_password_hash(new_pw)
    db.session.commit()
    return jsonify({'ok': True})


@app.route('/api/tts', methods=['POST'])
@login_required
def tts():
    data = request.get_json()
    text = data.get('text', '').strip()
    if not text:
        return jsonify({'error': 'No text provided.'}), 400
    if len(text) > 2000:
        text = text[:2000]

    if ELEVENLABS_API_KEY:
        try:
            url = f'https://api.elevenlabs.io/v1/text-to-speech/{ELEVENLABS_VOICE_ID}'
            headers = {
                'xi-api-key':   ELEVENLABS_API_KEY,
                'Content-Type': 'application/json'
            }
            payload = {
                'text':           text,
                'model_id':       'eleven_multilingual_v2',
                'voice_settings': {'stability': 0.5, 'similarity_boost': 0.75}
            }
            resp = requests.post(url, json=payload, headers=headers, timeout=60)
            if resp.status_code == 200:
                return Response(resp.content, mimetype='audio/mpeg')
            print(f'[ElevenLabs] error: {resp.status_code} {resp.text}')
        except Exception as e:
            print(f'[ElevenLabs] exception: {e}')

    try:
        tts_obj = gTTS(text=text, lang='en', slow=False)
        buf = io.BytesIO()
        tts_obj.write_to_fp(buf)
        buf.seek(0)
        return Response(buf.read(), mimetype='audio/mpeg')
    except Exception as e:
        print(f'[gTTS] error: {e}')
        return jsonify({'error': 'Text-to-speech failed.'}), 500


@app.route('/pricing')
@login_required
def pricing():
    return render_template('pricing.html')


@app.route('/checkout')
@login_required
def checkout():
    plan    = request.args.get('plan', 'premium')
    billing = request.args.get('billing', 'monthly')
    if plan not in PAID_PLANS:
        return redirect(url_for('pricing'))
    # TODO: integrate Stripe here.
    # Only set user.plan = plan after payment is confirmed (webhook),
    # never directly from this URL, or anyone could upgrade for free.
    flash(f'Checkout coming soon for {plan} ({billing})', 'info')
    return redirect(url_for('pricing'))


# ── Init ──────────────────────────────────────────────────────────────────────

with app.app_context():
    db.create_all()

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port)