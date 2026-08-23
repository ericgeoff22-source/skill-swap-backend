import os
from flask import Flask, request, jsonify
from flask_sqlalchemy import SQLAlchemy
from flask_cors import CORS
from datetime import datetime
from google.oauth2 import id_token
from google.auth.transport import requests

app = Flask(__name__)

# Enabled CORS Configuration with allowed headers
CORS(app, resources={r"/api/*": {"origins": "*"}}, supports_credentials=True, allow_headers=["Content-Type", "Authorization"])

# Add headers to resolve CORS preflight and cross-origin opener policy restrictions
@app.after_request
def add_header(response):
    response.headers['Access-Control-Allow-Origin'] = '*'
    response.headers['Access-Control-Allow-Headers'] = 'Content-Type, Authorization'
    response.headers['Access-Control-Allow-Methods'] = 'GET, POST, PUT, DELETE, OPTIONS'
    response.headers['Cross-Origin-Opener-Policy'] = 'same-origin-allow-popups'
    return response

# Database Configuration (Uses Supabase in Production, SQLite locally)
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///skill_swap.db")

# Convert postgres:// to postgresql:// for SQLAlchemy compatibility
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

app.config['SQLALCHEMY_DATABASE_URI'] = DATABASE_URL
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)

# Google OAuth Credentials
GOOGLE_CLIENT_ID = "3233493659-ie3n56m60tvmuu7j6agp9g0apaaiml7n.apps.googleusercontent.com"

# Database Model: User
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    google_id = db.Column(db.String(100), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    name = db.Column(db.String(100), nullable=False)
    picture = db.Column(db.String(255), nullable=True)

    def to_dict(self):
        return {
            "id": self.id,
            "google_id": self.google_id,
            "email": self.email,
            "name": self.name,
            "picture": self.picture
        }

# Database Model: Skill Listing
class SkillListing(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(100), nullable=False)
    learn_skill = db.Column(db.String(100), nullable=False)
    category = db.Column(db.String(50), nullable=False)
    description = db.Column(db.Text, nullable=False)
    offered_by = db.Column(db.String(50), nullable=False)
    location = db.Column(db.String(50), default="Remote")

    def to_dict(self):
        return {
            "id": self.id,
            "title": self.title,
            "learn_skill": self.learn_skill,
            "category": self.category,
            "description": self.description,
            "offered_by": self.offered_by,
            "location": self.location
        }

# Database Model: Trade Request
class TradeRequest(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    skill_id = db.Column(db.Integer, db.ForeignKey('skill_listing.id'), nullable=False)
    requested_by = db.Column(db.String(50), nullable=False)
    offered_skill = db.Column(db.String(100), nullable=True)
    message = db.Column(db.Text, nullable=True)
    status = db.Column(db.String(20), default="Pending")

    def to_dict(self):
        return {
            "id": self.id,
            "skill_id": self.skill_id,
            "requested_by": self.requested_by,
            "offered_skill": self.offered_skill,
            "message": self.message,
            "status": self.status
        }

# Database Model: Chat Message
class ChatMessage(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    trade_id = db.Column(db.Integer, db.ForeignKey('trade_request.id'), nullable=False)
    sender = db.Column(db.String(50), nullable=False)
    text = db.Column(db.Text, nullable=False)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            "id": self.id,
            "trade_id": self.trade_id,
            "sender": self.sender,
            "text": self.text,
            "timestamp": self.timestamp.strftime("%I:%M %p")
        }

with app.app_context():
    db.create_all()

# --- Auth Route ---

@app.route('/api/auth/google', methods=['POST'])
def google_auth():
    data = request.get_json()
    token = data.get('token')
    if not token:
        return jsonify({"error": "Token is required"}), 400

    try:
        # Verify token with Google's public keys
        id_info = id_token.verify_oauth2_token(token, requests.Request(), GOOGLE_CLIENT_ID)
        google_id = id_info['sub']
        email = id_info['email']
        name = id_info.get('name', 'User')
        picture = id_info.get('picture', '')

        # Find existing user or register new account
        user = User.query.filter_by(google_id=google_id).first()
        if not user:
            user = User(google_id=google_id, email=email, name=name, picture=picture)
            db.session.add(user)
            db.session.commit()

        return jsonify(user.to_dict()), 200
    except ValueError:
        return jsonify({"error": "Invalid Google token"}), 400

# --- Skills Routes ---

@app.route('/api/skills', methods=['GET'])
def get_skills():
    search_query = request.args.get('search', '', type=str)
    category_query = request.args.get('category', '', type=str)

    query = SkillListing.query

    if search_query:
        search_pattern = f"%{search_query}%"
        query = query.filter(
            (SkillListing.title.ilike(search_pattern)) |
            (SkillListing.learn_skill.ilike(search_pattern)) |
            (SkillListing.description.ilike(search_pattern)) |
            (SkillListing.offered_by.ilike(search_pattern))
        )

    if category_query and category_query.lower() != 'all':
        query = query.filter(SkillListing.category.ilike(category_query))

    skills = query.all()
    return jsonify([skill.to_dict() for skill in skills]), 200

@app.route('/api/skills', methods=['POST'])
def create_skill():
    data = request.get_json()
    if not data or not data.get('title') or not data.get('learn_skill') or not data.get('offered_by'):
        return jsonify({"error": "Missing required fields"}), 400

    new_skill = SkillListing(
        title=data['title'],
        learn_skill=data['learn_skill'],
        category=data.get('category', 'General'),
        description=data.get('description', ''),
        offered_by=data['offered_by'],
        location=data.get('location', 'Remote')
    )
    
    db.session.add(new_skill)
    db.session.commit()
    return jsonify(new_skill.to_dict()), 201

@app.route('/api/skills/<int:skill_id>', methods=['DELETE'])
def delete_skill(skill_id):
    skill = SkillListing.query.get(skill_id)
    if not skill:
        return jsonify({"error": "Skill listing not found"}), 404

    try:
        # Find all trade requests linked to this skill
        trade_requests = TradeRequest.query.filter_by(skill_id=skill_id).all()
        trade_ids = [trade.id for trade in trade_requests]

        # Delete all chat messages associated with those trade requests
        if trade_ids:
            ChatMessage.query.filter(ChatMessage.trade_id.in_(trade_ids)).delete(synchronize_session=False)

        # Delete the trade requests themselves
        TradeRequest.query.filter_by(skill_id=skill_id).delete(synchronize_session=False)

        # Delete the main skill listing
        db.session.delete(skill)
        db.session.commit()

        return jsonify({"message": "Skill listing deleted successfully", "id": skill_id}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": f"Failed to delete listing: {str(e)}"}), 500

@app.route('/api/skills/<int:skill_id>', methods=['PUT'])
def update_skill(skill_id):
    skill = SkillListing.query.get(skill_id)
    if not skill:
        return jsonify({"error": "Skill listing not found"}), 404

    data = request.get_json()
    if not data:
        return jsonify({"error": "No data provided"}), 400

    skill.title = data.get('title', skill.title)
    skill.learn_skill = data.get('learn_skill', skill.learn_skill)
    skill.category = data.get('category', skill.category)
    skill.description = data.get('description', skill.description)
    skill.offered_by = data.get('offered_by', skill.offered_by)
    skill.location = data.get('location', skill.location)

    db.session.commit()
    return jsonify(skill.to_dict()), 200

# --- Trades & Chat Routes ---

@app.route('/api/trades', methods=['POST'])
def create_trade_request():
    data = request.get_json()
    if not data or not data.get('skill_id') or not data.get('requested_by'):
        return jsonify({"error": "Missing required fields"}), 400

    skill = SkillListing.query.get(data['skill_id'])
    if not skill:
        return jsonify({"error": "Skill listing not found"}), 404

    if skill.offered_by.strip().lower() == data['requested_by'].strip().lower():
        return jsonify({"error": "You cannot propose a trade on your own listing."}), 400

    new_trade = TradeRequest(
        skill_id=data['skill_id'],
        requested_by=data['requested_by'],
        offered_skill=data.get('offered_skill', ''),
        message=data.get('message', '')
    )

    db.session.add(new_trade)
    db.session.commit()
    return jsonify(new_trade.to_dict()), 201

@app.route('/api/trades', methods=['GET'])
def get_trade_requests():
    user = request.args.get('user', type=str)
    skill_id = request.args.get('skill_id', type=int)

    query = db.session.query(TradeRequest, SkillListing).join(
        SkillListing, TradeRequest.skill_id == SkillListing.id
    )

    if skill_id:
        query = query.filter(TradeRequest.skill_id == skill_id)

    if user:
        query = query.filter(
            (SkillListing.offered_by.ilike(user.strip())) |
            (TradeRequest.requested_by.ilike(user.strip()))
        )

    results = []
    for trade, skill in query.all():
        trade_dict = trade.to_dict()
        trade_dict['listing_title'] = skill.title
        trade_dict['offered_by'] = skill.offered_by
        trade_dict['learn_skill'] = skill.learn_skill
        results.append(trade_dict)

    return jsonify(results), 200

@app.route('/api/trades/<int:trade_id>', methods=['PUT'])
def update_trade_status(trade_id):
    trade = TradeRequest.query.get(trade_id)
    if not trade:
        return jsonify({"error": "Trade request not found"}), 404

    data = request.get_json()
    if not data or 'status' not in data:
        return jsonify({"error": "Status is required"}), 400

    trade.status = data['status']
    db.session.commit()
    return jsonify(trade.to_dict()), 200

@app.route('/api/trades/<int:trade_id>/messages', methods=['GET'])
def get_trade_messages(trade_id):
    messages = ChatMessage.query.filter_by(trade_id=trade_id).order_by(ChatMessage.timestamp.asc()).all()
    return jsonify([msg.to_dict() for msg in messages]), 200

@app.route('/api/trades/<int:trade_id>/messages', methods=['POST'])
def send_trade_message(trade_id):
    data = request.get_json()
    if not data or not data.get('sender') or not data.get('text'):
        return jsonify({"error": "Missing sender or text"}), 400

    new_msg = ChatMessage(
        trade_id=trade_id,
        sender=data['sender'],
        text=data['text']
    )
    db.session.add(new_msg)
    db.session.commit()
    return jsonify(new_msg.to_dict()), 201

if __name__ == '__main__':
    app.run(debug=True, port=5000)