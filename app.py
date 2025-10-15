from flask import Flask, request, jsonify
from flask_cors import CORS
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
import jwt
import os
from datetime import datetime, timedelta, UTC
import asyncio
from main import main as run_twitter_analysis
import json
import base64
import uuid
import hashlib

app = Flask(__name__)
CORS(app, resources={
    r"/*": {
        "origins": ["http://localhost:3001", "http://127.0.0.1:3001", "http://localhost:5000", "http://127.0.0.1:5000", "null"],
        "methods": ["GET", "POST", "DELETE", "OPTIONS"],
        "allow_headers": ["Content-Type", "Authorization"],
        "supports_credentials": True
    }
})

app.config['SECRET_KEY'] = 'your-secret-key' 
app.config['SQLALCHEMY_DATABASE_URI'] = 'mysql://root:1234@localhost/login_system'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(255), nullable=False)
    email = db.Column(db.String(255), unique=True, nullable=False)
    password = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(UTC))
    x_username = db.Column(db.String(255))
    x_email = db.Column(db.String(255))
    x_password = db.Column(db.String(255))
    tweet_analyses = db.relationship('TweetAnalysis', backref='user', lazy=True)

class TweetAnalysis(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    query = db.Column(db.String(255), nullable=False)
    total_tweets = db.Column(db.Integer, nullable=False)
    average_likes = db.Column(db.Float, nullable=False)
    average_retweets = db.Column(db.Float, nullable=False)
    positive_tweets = db.Column(db.Integer, nullable=False)
    negative_tweets = db.Column(db.Integer, nullable=False)
    overall_sentiment = db.Column(db.Float, nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(UTC))
    tweet_dates = db.relationship('TweetDate', backref='analysis', lazy=True, cascade='all, delete-orphan')

class TweetDate(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    analysis_id = db.Column(db.Integer, db.ForeignKey('tweet_analysis.id'), nullable=False)
    date = db.Column(db.Date, nullable=False)
    tweet_count = db.Column(db.Integer, nullable=False)

with app.app_context():
    db.create_all()

def generate_token(user_id, email):
    return jwt.encode(
        {
            'userId': user_id,
            'email': email,
            'exp': datetime.now(UTC) + timedelta(hours=1)
        },
        app.config['SECRET_KEY'],
        algorithm='HS256'
    )

def verify_token(token):
    try:
        decoded = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'])
        return decoded, None
    except jwt.ExpiredSignatureError:
        return None, "Your session has expired, please log out and log in again"
    except jwt.InvalidTokenError:
        return None, "Invalid token"

@app.route('/register', methods=['POST'])
def register():
    data = request.get_json()
    
    if User.query.filter_by(email=data['email']).first():
        return jsonify({'message': 'Email already registered'}), 400
    
    hashed_password = generate_password_hash(data['password'])
    new_user = User(
        name=data['name'],
        email=data['email'],
        password=hashed_password
    )
    
    db.session.add(new_user)
    db.session.commit()
    
    return jsonify({'message': 'User registered successfully'}), 201

@app.route('/login', methods=['POST'])
def login():
    data = request.get_json()
    user = User.query.filter_by(email=data['email']).first()
    
    if not user or not check_password_hash(user.password, data['password']):
        return jsonify({'message': 'Invalid email or password'}), 401
    
    token = generate_token(user.id, user.email)
    
    return jsonify({
        'message': 'Login successful',
        'token': token,
        'user': {
            'id': user.id,
            'name': user.name,
            'email': user.email,
            'x_username': user.x_username,
            'x_email': user.x_email,
            'x_password': user.x_password
        }
    })

@app.route('/update-x-credentials', methods=['POST'])
def update_x_credentials():
    token = request.headers.get('Authorization', '').split(' ')[1]
    if not token:
        return jsonify({'message': 'No token provided'}), 401
    
    decoded, error_message = verify_token(token)
    if error_message:
        return jsonify({'message': error_message}), 401
    
    data = request.get_json()
    if not data or not all(key in data for key in ['x_username', 'x_email', 'x_password']):
        return jsonify({'message': 'Missing required fields'}), 400
    
    try:
        user = User.query.get(decoded['userId'])
        if not user:
            return jsonify({'message': 'User not found'}), 404
        
        user.x_username = data['x_username']
        user.x_email = data['x_email']
        user.x_password = data['x_password']
        
        db.session.commit()
        
        return jsonify({
            'message': 'X credentials updated successfully',
            'user': {
                'id': user.id,
                'name': user.name,
                'email': user.email,
                'x_username': user.x_username,
                'x_email': user.x_email,
                'x_password': user.x_password
            }
        })
    
    except Exception as e:
        print(f"Error updating X credentials: {str(e)}")
        return jsonify({
            'message': 'Error updating X credentials',
            'error': str(e)
        }), 500

@app.route('/update-query', methods=['POST'])
def update_query():
    token = request.headers.get('Authorization', '').split(' ')[1]
    if not token:
        return jsonify({'message': 'No token provided'}), 401
    
    decoded, error_message = verify_token(token)
    if error_message:
        return jsonify({'message': error_message}), 401
    
    data = request.get_json()
    if not data or 'query' not in data:
        return jsonify({'message': 'Query is required'}), 400
    
    try:
        user = db.session.get(User, decoded['userId'])
        if not user:
            return jsonify({'message': 'User not found'}), 404
            
        if not user.x_username or not user.x_email or not user.x_password:
            return jsonify({'message': 'X credentials not set up'}), 400
            
        query = data['query'].strip()
        min_tweets = data.get('min_tweets', 10)  
        page = data.get('page', 'Latest')  
        
        if not query:
            return jsonify({'message': 'Query cannot be empty'}), 400
            
        print(f"Running analysis with query: {query}, min_tweets: {min_tweets}, page: {page}")
        
        session_id = hashlib.md5(f"{user.x_username}{user.x_email}".encode()).hexdigest()
        config_file = f'config_{session_id}.ini'
        
        try:
            with open(config_file, 'w') as f:
                f.write(f"""[X]
username = {user.x_username}
email = {user.x_email}
password = {user.x_password}
""")
            
            analysis_results = asyncio.run(run_twitter_analysis(query, min_tweets=min_tweets, page=page, session_id=session_id))
            
            if data.get('save_results', False):
                new_analysis = TweetAnalysis(
                    user_id=user.id,
                    query=query,
                    total_tweets=analysis_results['tweet_stats']['total_tweets'],
                    average_likes=analysis_results['tweet_stats']['average_likes'],
                    average_retweets=analysis_results['tweet_stats']['average_retweets'],
                    positive_tweets=analysis_results['sentiment_stats']['positive_tweets'],
                    negative_tweets=analysis_results['sentiment_stats']['negative_tweets'],
                    overall_sentiment=analysis_results['sentiment_stats']['average_sentiment']
                )
                
                if 'tweet_dates' in analysis_results['tweet_stats']:
                    for date_data in analysis_results['tweet_stats']['tweet_dates']:
                        tweet_date = TweetDate(
                            date=datetime.strptime(date_data['date'], '%Y-%m-%d').date(),
                            tweet_count=date_data['count']
                        )
                        new_analysis.tweet_dates.append(tweet_date)
                
                db.session.add(new_analysis)
                db.session.commit()
            
            return jsonify({
                'tweet_stats': analysis_results['tweet_stats'],
                'sentiment_stats': analysis_results['sentiment_stats'],
                'saved': data.get('save_results', False),
                'graphs': analysis_results['graphs']
            })
        except Exception as e:
            error_message = str(e)
            print(f"Error in analysis: {error_message}")
            
            if "banned" in error_message.lower() or "suspended" in error_message.lower():
                return jsonify({
                    'message': "The X account you're using has been banned or suspended. Please try with a different account.",
                    'error': error_message
                }), 429
            elif "wrong password" in error_message.lower():
                return jsonify({
                    'message': "The X (Twitter) password you provided is incorrect. Please check your credentials and try again.",
                    'error': error_message
                }), 400
            elif "rate limit" in error_message.lower():
                return jsonify({
                    'message': "Rate limit reached. Please try again later.",
                    'error': error_message
                }), 429
            else:
                return jsonify({
                    'message': 'Error running analysis. Please try again, and if the error persists login on X to bypass the unusual connection error or to check if the account is banned or suspended.',
                    'error': error_message
                }), 500
        finally:
            try:
                if os.path.exists(config_file):
                    os.remove(config_file)
                    print(f"Cleaned up config file: {config_file}")
            except Exception as e:
                print(f"Error cleaning up config file {config_file}: {e}")
                try:
                    import time
                    time.sleep(1)  
                    if os.path.exists(config_file):
                        os.remove(config_file)
                        print(f"Successfully cleaned up config file on retry: {config_file}")
                except Exception as retry_e:
                    print(f"Failed to clean up config file {config_file} even after retry: {retry_e}")
                    
    except Exception as e:
        print(f"Error in update_query: {str(e)}")
        return jsonify({
            'message': 'Error processing request. Please try again.',
            'error': str(e)
        }), 500

@app.route('/get-saved-analyses', methods=['GET'])
def get_saved_analyses():
    token = request.headers.get('Authorization', '').split(' ')[1]
    if not token:
        return jsonify({'message': 'No token provided'}), 401
    
    try:
        decoded, error = verify_token(token)
        if error:
            return jsonify({'message': error}), 401
        if not decoded:
            return jsonify({'message': 'Invalid token'}), 401
        
        print(f"Decoded token: {decoded}")  
        
        user = db.session.get(User, decoded['userId'])
        if not user:
            return jsonify({'message': 'User not found'}), 404
        
        print(f"Found user: {user.id}")  
        
        stmt = db.select(TweetAnalysis).where(TweetAnalysis.user_id == user.id).order_by(TweetAnalysis.created_at.desc())
        analyses = db.session.execute(stmt).scalars().all()
        
        print(f"Found {len(analyses)} analyses")  
        
        analyses_list = [{
            'id': analysis.id,
            'query': analysis.query,
            'total_tweets': analysis.total_tweets,
            'average_likes': analysis.average_likes,
            'average_retweets': analysis.average_retweets,
            'positive_tweets': analysis.positive_tweets,
            'negative_tweets': analysis.negative_tweets,
            'overall_sentiment': analysis.overall_sentiment,
            'created_at': analysis.created_at.strftime('%Y-%m-%d %H:%M:%S'),
            'tweet_dates': [{
                'date': tweet_date.date.strftime('%Y-%m-%d'),
                'count': tweet_date.tweet_count
            } for tweet_date in analysis.tweet_dates]
        } for analysis in analyses]
        
        return jsonify({'analyses': analyses_list})
    except Exception as e:
        print(f"Error in get_saved_analyses: {str(e)}")
        print(f"Error type: {type(e)}")
        import traceback
        print(f"Traceback: {traceback.format_exc()}")
        return jsonify({'message': 'Error fetching analyses', 'error': str(e)}), 500

@app.route('/save-analysis', methods=['POST'])
def save_analysis():
    token = request.headers.get('Authorization', '').split(' ')[1]
    if not token:
        return jsonify({'message': 'No token provided'}), 401
    
    decoded, error = verify_token(token)
    if error:
        return jsonify({'message': error}), 401
    if not decoded:
        return jsonify({'message': 'Invalid token'}), 401
    
    data = request.get_json()
    if not data or not all(key in data for key in ['query', 'tweet_stats', 'sentiment_stats']):
        return jsonify({'message': 'Missing required data'}), 400
    
    try:
        user = db.session.get(User, decoded['userId'])
        if not user:
            return jsonify({'message': 'User not found'}), 404
        
        new_analysis = TweetAnalysis(
            user_id=user.id,
            query=data['query'],
            total_tweets=data['tweet_stats']['total_tweets'],
            average_likes=data['tweet_stats']['average_likes'],
            average_retweets=data['tweet_stats']['average_retweets'],
            positive_tweets=data['sentiment_stats']['positive_tweets'],
            negative_tweets=data['sentiment_stats']['negative_tweets'],
            overall_sentiment=data['sentiment_stats']['average_sentiment']
        )
        
        if 'tweet_dates' in data:
            for date_data in data['tweet_dates']:
                tweet_date = TweetDate(
                    date=datetime.strptime(date_data['date'], '%Y-%m-%d').date(),
                    tweet_count=date_data['count']
                )
                new_analysis.tweet_dates.append(tweet_date)
        
        db.session.add(new_analysis)
        db.session.commit()
        
        return jsonify({
            'message': 'Analysis saved successfully',
            'analysis_id': new_analysis.id
        })
    except Exception as e:
        db.session.rollback()
        print(f"Error saving analysis: {str(e)}") 
        return jsonify({
            'message': 'Error saving analysis',
            'error': str(e)
        }), 500

@app.route('/delete-analysis/<int:analysis_id>', methods=['DELETE'])
def delete_analysis(analysis_id):
    token = request.headers.get('Authorization', '').split(' ')[1]
    if not token:
        return jsonify({'message': 'No token provided'}), 401
    
    decoded, error = verify_token(token)
    if error:
        return jsonify({'message': error}), 401
    if not decoded:
        return jsonify({'message': 'Invalid token'}), 401
    
    try:
        user = db.session.get(User, decoded['userId'])
        if not user:
            return jsonify({'message': 'User not found'}), 404
        
        analysis = db.session.get(TweetAnalysis, analysis_id)
        if not analysis:
            return jsonify({'message': 'Analysis not found'}), 404
            
        if analysis.user_id != user.id:
            return jsonify({'message': 'Unauthorized'}), 403
        
        db.session.delete(analysis)
        db.session.commit()
        
        return jsonify({'message': 'Analysis deleted successfully'})
    except Exception as e:
        print(f"Error in delete_analysis: {str(e)}")
        return jsonify({'message': 'Error deleting analysis', 'error': str(e)}), 500

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=3001, debug=True) 