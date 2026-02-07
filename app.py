"""
MAIN FLASK APPLICATION
======================
This is the web server that handles:
- Page routes (serving HTML templates)
- API routes (JSON endpoints for the frontend JS)
- User auth (login, register, sessions)
- Friend management
- Trip request CRUD
- Triggering the AI matcher
- Notification delivery

Why Flask: Lightweight, easy to learn, perfect for Python web apps.
Run with: python app.py
"""

import json
import os
from datetime import datetime, date, time

from flask import Flask, render_template, request, redirect, url_for, jsonify, flash, session
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash

from models import db, User, Friendship, TripRequest, CarpoolMatch, CarpoolMember, Notification
from matcher import find_matches_for_request, run_global_matching, haversine_km

# ─── App Setup ───────────────────────────────────────────────────────
app = Flask(__name__)
app.config['SECRET_KEY'] = 'carpool-app-dev-secret-key-change-in-production'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///carpool.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db.init_app(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'


@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))


# ─── Create tables on first run ─────────────────────────────────────
with app.app_context():
    db.create_all()


# ══════════════════════════════════════════════════════════════════════
#  PAGE ROUTES (serve HTML)
# ══════════════════════════════════════════════════════════════════════

@app.route('/')
def index():
    """Landing page / dashboard"""
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    return render_template('index.html')


@app.route('/dashboard')
@login_required
def dashboard():
    """Main app dashboard after login"""
    # Get user's recent requests
    my_requests = TripRequest.query.filter_by(user_id=current_user.id)\
        .order_by(TripRequest.created_at.desc()).limit(10).all()

    # Get unread notifications
    notifications = Notification.query.filter_by(user_id=current_user.id, is_read=False)\
        .order_by(Notification.created_at.desc()).all()

    # Get friend count
    friend_count = Friendship.query.filter_by(user_id=current_user.id, status='accepted').count()

    # Get pending friend requests received
    pending_requests = Friendship.query.filter_by(friend_id=current_user.id, status='pending').all()

    return render_template('dashboard.html',
                           requests=my_requests,
                           notifications=notifications,
                           friend_count=friend_count,
                           pending_requests=pending_requests)


@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))

    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')

        user = User.query.filter_by(username=username).first()
        if user and check_password_hash(user.password_hash, password):
            login_user(user)
            return redirect(url_for('dashboard'))
        flash('Invalid username or password', 'error')

    return render_template('login.html')


@app.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))

    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        email = request.form.get('email', '').strip()
        password = request.form.get('password', '')

        if User.query.filter_by(username=username).first():
            flash('Username already taken', 'error')
        elif User.query.filter_by(email=email).first():
            flash('Email already registered', 'error')
        elif len(password) < 4:
            flash('Password must be at least 4 characters', 'error')
        else:
            user = User(
                username=username,
                email=email,
                password_hash=generate_password_hash(password)
            )
            db.session.add(user)
            db.session.commit()
            login_user(user)
            flash('Account created! Welcome aboard.', 'success')
            return redirect(url_for('dashboard'))

    return render_template('register.html')


@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('index'))


# ══════════════════════════════════════════════════════════════════════
#  API ROUTES (JSON endpoints)
# ══════════════════════════════════════════════════════════════════════

# ─── Trip Requests ───────────────────────────────────────────────────

@app.route('/api/trips', methods=['POST'])
@login_required
def create_trip():
    """
    Create a new trip request.
    Frontend sends JSON with all trip parameters.
    After creating, immediately triggers matching.
    """
    data = request.get_json()
    if not data:
        return jsonify({'error': 'No data provided'}), 400

    try:
        trip = TripRequest(
            user_id=current_user.id,
            trip_date=date.fromisoformat(data['trip_date']),
            trip_time=time.fromisoformat(data['trip_time']),
            flexibility_minutes=int(data.get('flexibility_minutes', 30)),
            start_address=data['start_address'],
            start_lat=float(data['start_lat']),
            start_lng=float(data['start_lng']),
            dest_address=data['dest_address'],
            dest_lat=float(data['dest_lat']),
            dest_lng=float(data['dest_lng']),
            has_car=bool(data.get('has_car', False)),
            available_seats=int(data.get('available_seats', 0)),
            status='open'
        )
        db.session.add(trip)
        db.session.commit()

        # Immediately try to find matches
        matches = find_matches_for_request(trip.id)

        return jsonify({
            'success': True,
            'trip': trip.to_dict(),
            'matches_found': len(matches)
        }), 201

    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 400


@app.route('/api/trips', methods=['GET'])
@login_required
def get_my_trips():
    """Get all trip requests for current user"""
    trips = TripRequest.query.filter_by(user_id=current_user.id)\
        .order_by(TripRequest.created_at.desc()).all()
    return jsonify([t.to_dict() for t in trips])


@app.route('/api/trips/<int:trip_id>', methods=['DELETE'])
@login_required
def cancel_trip(trip_id):
    """Cancel a trip request"""
    trip = TripRequest.query.get_or_404(trip_id)
    if trip.user_id != current_user.id:
        return jsonify({'error': 'Unauthorized'}), 403
    trip.status = 'cancelled'
    db.session.commit()
    return jsonify({'success': True})


# ─── Friends ─────────────────────────────────────────────────────────

@app.route('/api/friends', methods=['GET'])
@login_required
def get_friends():
    """Get list of accepted friends"""
    friendships = Friendship.query.filter_by(user_id=current_user.id, status='accepted').all()
    friends = []
    for f in friendships:
        friend = User.query.get(f.friend_id)
        if friend:
            friends.append({
                'id': friend.id,
                'username': friend.username,
                'email': friend.email
            })
    return jsonify(friends)


@app.route('/api/friends/request', methods=['POST'])
@login_required
def send_friend_request():
    """Send a friend request by username"""
    data = request.get_json()
    username = data.get('username', '').strip()

    if not username:
        return jsonify({'error': 'Username required'}), 400

    friend = User.query.filter_by(username=username).first()
    if not friend:
        return jsonify({'error': 'User not found'}), 404
    if friend.id == current_user.id:
        return jsonify({'error': 'Cannot add yourself'}), 400

    # Check if already friends or pending
    existing = Friendship.query.filter_by(user_id=current_user.id, friend_id=friend.id).first()
    if existing:
        return jsonify({'error': f'Already {existing.status}'}), 400

    # Create friend request
    fr = Friendship(user_id=current_user.id, friend_id=friend.id, status='pending')
    db.session.add(fr)

    # Notify the friend
    notif = Notification(
        user_id=friend.id,
        message=f"👋 {current_user.username} sent you a friend request!",
        notification_type='friend_request'
    )
    db.session.add(notif)
    db.session.commit()

    return jsonify({'success': True, 'message': f'Friend request sent to {username}'})


@app.route('/api/friends/respond', methods=['POST'])
@login_required
def respond_friend_request():
    """Accept or reject a friend request"""
    data = request.get_json()
    requester_id = data.get('user_id')
    action = data.get('action')  # 'accept' or 'reject'

    fr = Friendship.query.filter_by(user_id=requester_id, friend_id=current_user.id, status='pending').first()
    if not fr:
        return jsonify({'error': 'No pending request found'}), 404

    if action == 'accept':
        fr.status = 'accepted'
        # Create reverse friendship (mutual)
        reverse = Friendship(user_id=current_user.id, friend_id=requester_id, status='accepted')
        db.session.add(reverse)

        # Notify requester
        notif = Notification(
            user_id=requester_id,
            message=f"✅ {current_user.username} accepted your friend request!",
            notification_type='friend_request'
        )
        db.session.add(notif)
    else:
        fr.status = 'rejected'

    db.session.commit()
    return jsonify({'success': True})


@app.route('/api/friends/pending', methods=['GET'])
@login_required
def get_pending_requests():
    """Get pending friend requests received"""
    pending = Friendship.query.filter_by(friend_id=current_user.id, status='pending').all()
    result = []
    for p in pending:
        user = User.query.get(p.user_id)
        if user:
            result.append({
                'user_id': user.id,
                'username': user.username,
                'email': user.email,
                'sent_at': p.created_at.isoformat()
            })
    return jsonify(result)


@app.route('/api/users/search', methods=['GET'])
@login_required
def search_users():
    """Search users by username (for adding friends)"""
    q = request.args.get('q', '').strip()
    if len(q) < 2:
        return jsonify([])

    users = User.query.filter(
        User.username.ilike(f'%{q}%'),
        User.id != current_user.id
    ).limit(10).all()

    # Check friendship status for each
    results = []
    for u in users:
        friendship = Friendship.query.filter_by(user_id=current_user.id, friend_id=u.id).first()
        results.append({
            'id': u.id,
            'username': u.username,
            'status': friendship.status if friendship else 'none'
        })

    return jsonify(results)


# ─── Matches ─────────────────────────────────────────────────────────

@app.route('/api/matches', methods=['GET'])
@login_required
def get_my_matches():
    """Get all carpool matches involving current user"""
    # Matches where user is driver
    driver_matches = CarpoolMatch.query.join(TripRequest).filter(
        TripRequest.user_id == current_user.id
    ).all()

    # Matches where user is rider
    rider_member = CarpoolMember.query.join(TripRequest, CarpoolMember.request_id == TripRequest.id).filter(
        TripRequest.user_id == current_user.id
    ).all()
    rider_match_ids = [m.match_id for m in rider_member]
    rider_matches = CarpoolMatch.query.filter(CarpoolMatch.id.in_(rider_match_ids)).all() if rider_match_ids else []

    all_matches = list(set(driver_matches + rider_matches))
    result = []

    for match in all_matches:
        driver_req = TripRequest.query.get(match.driver_request_id)
        members = CarpoolMember.query.filter_by(match_id=match.id).all()
        member_details = []
        for m in members:
            req = TripRequest.query.get(m.request_id)
            member_details.append({
                'username': req.user.username,
                'start_address': req.start_address,
                'start_lat': req.start_lat,
                'start_lng': req.start_lng,
                'pickup_order': m.pickup_order,
                'status': m.status
            })

        result.append({
            'id': match.id,
            'driver': driver_req.user.username,
            'driver_start': driver_req.start_address,
            'destination': driver_req.dest_address,
            'dest_lat': driver_req.dest_lat,
            'dest_lng': driver_req.dest_lng,
            'driver_start_lat': driver_req.start_lat,
            'driver_start_lng': driver_req.start_lng,
            'trip_date': driver_req.trip_date.isoformat(),
            'trip_time': driver_req.trip_time.strftime('%H:%M'),
            'match_score': match.match_score,
            'route_data': json.loads(match.route_data) if match.route_data else None,
            'members': member_details,
            'status': match.status,
            'is_driver': driver_req.user_id == current_user.id
        })

    return jsonify(result)


@app.route('/api/matches/<int:match_id>/respond', methods=['POST'])
@login_required
def respond_to_match(match_id):
    """Accept or decline a carpool match"""
    data = request.get_json()
    action = data.get('action')  # 'accept' or 'decline'

    match = CarpoolMatch.query.get_or_404(match_id)

    # Find user's membership
    member = CarpoolMember.query.join(TripRequest, CarpoolMember.request_id == TripRequest.id).filter(
        CarpoolMember.match_id == match_id,
        TripRequest.user_id == current_user.id
    ).first()

    # Or user is the driver
    driver_req = TripRequest.query.get(match.driver_request_id)
    is_driver = driver_req.user_id == current_user.id

    if action == 'accept':
        if member:
            member.status = 'accepted'
        if is_driver:
            match.status = 'confirmed'
        # Check if all members accepted
        all_members = CarpoolMember.query.filter_by(match_id=match_id).all()
        if all(m.status == 'accepted' for m in all_members):
            match.status = 'confirmed'
    elif action == 'decline':
        if member:
            member.status = 'rejected'
            member.request.status = 'open'  # Re-open for new matches
        if is_driver:
            match.status = 'cancelled'
            for m in CarpoolMember.query.filter_by(match_id=match_id).all():
                m.request.status = 'open'

    db.session.commit()
    return jsonify({'success': True})


# ─── Notifications ───────────────────────────────────────────────────

@app.route('/api/notifications', methods=['GET'])
@login_required
def get_notifications():
    """Get user's notifications"""
    notifs = Notification.query.filter_by(user_id=current_user.id)\
        .order_by(Notification.created_at.desc()).limit(50).all()
    return jsonify([{
        'id': n.id,
        'message': n.message,
        'type': n.notification_type,
        'match_id': n.match_id,
        'is_read': n.is_read,
        'created_at': n.created_at.isoformat()
    } for n in notifs])


@app.route('/api/notifications/read', methods=['POST'])
@login_required
def mark_notifications_read():
    """Mark all notifications as read"""
    Notification.query.filter_by(user_id=current_user.id, is_read=False)\
        .update({'is_read': True})
    db.session.commit()
    return jsonify({'success': True})


# ─── Manual Match Trigger ────────────────────────────────────────────

@app.route('/api/match/run', methods=['POST'])
@login_required
def trigger_matching():
    """Manually trigger the global matching engine"""
    count = run_global_matching()
    return jsonify({'matches_created': count})


# ─── Seed Demo Data ──────────────────────────────────────────────────

@app.route('/api/seed-demo', methods=['POST'])
def seed_demo():
    """
    Create demo users and friend connections for testing.
    Call this once to populate the app with test data.
    """
    demo_users = [
        ('alice', 'alice@demo.com', 'pass'),
        ('bob', 'bob@demo.com', 'pass'),
        ('charlie', 'charlie@demo.com', 'pass'),
        ('diana', 'diana@demo.com', 'pass'),
        ('eve', 'eve@demo.com', 'pass'),
    ]

    created = []
    for username, email, password in demo_users:
        if not User.query.filter_by(username=username).first():
            user = User(
                username=username,
                email=email,
                password_hash=generate_password_hash(password)
            )
            db.session.add(user)
            created.append(username)

    db.session.commit()

    # Make them all friends with each other
    users = User.query.filter(User.username.in_([u[0] for u in demo_users])).all()
    for i, u1 in enumerate(users):
        for u2 in users[i+1:]:
            if not Friendship.query.filter_by(user_id=u1.id, friend_id=u2.id).first():
                f1 = Friendship(user_id=u1.id, friend_id=u2.id, status='accepted')
                f2 = Friendship(user_id=u2.id, friend_id=u1.id, status='accepted')
                db.session.add(f1)
                db.session.add(f2)

    db.session.commit()

    # Create some demo trip requests
    from datetime import date as d, time as t, timedelta
    tomorrow = d.today() + timedelta(days=1)

    demo_trips = [
        # Alice: has a car, going from NJ to NYC
        ('alice', tomorrow, t(8, 30), '123 Main St, New Brunswick, NJ', 40.4862, -74.4518,
         'Times Square, New York, NY', 40.7580, -73.9855, True, 3),
        # Bob: needs a ride, similar route
        ('bob', tomorrow, t(8, 45), '456 College Ave, New Brunswick, NJ', 40.4986, -74.4479,
         'Penn Station, New York, NY', 40.7506, -73.9935, False, 0),
        # Charlie: needs a ride, nearby
        ('charlie', tomorrow, t(9, 0), '789 Easton Ave, Somerset, NJ', 40.5087, -74.4735,
         'Grand Central, New York, NY', 40.7527, -73.9772, False, 0),
        # Diana: has a car, different route
        ('diana', tomorrow, t(9, 15), '321 Hamilton St, New Brunswick, NJ', 40.4960, -74.4471,
         'Brooklyn Bridge, New York, NY', 40.7061, -73.9969, True, 2),
        # Eve: needs a ride to Brooklyn
        ('eve', tomorrow, t(9, 0), '555 Livingston Ave, New Brunswick, NJ', 40.4940, -74.4533,
         'Downtown Brooklyn, NY', 40.6928, -73.9903, False, 0),
    ]

    for uname, trip_date, trip_time, start_addr, slat, slng, dest_addr, dlat, dlng, has_car, seats in demo_trips:
        user = User.query.filter_by(username=uname).first()
        if user and not TripRequest.query.filter_by(user_id=user.id, trip_date=trip_date).first():
            trip = TripRequest(
                user_id=user.id,
                trip_date=trip_date,
                trip_time=trip_time,
                flexibility_minutes=30,
                start_address=start_addr,
                start_lat=slat,
                start_lng=slng,
                dest_address=dest_addr,
                dest_lat=dlat,
                dest_lng=dlng,
                has_car=has_car,
                available_seats=seats
            )
            db.session.add(trip)

    db.session.commit()

    return jsonify({
        'success': True,
        'users_created': created,
        'message': 'Demo data seeded! Login with username: alice/bob/charlie/diana/eve, password: pass'
    })


# ══════════════════════════════════════════════════════════════════════
#  RUN SERVER
# ══════════════════════════════════════════════════════════════════════
if __name__ == '__main__':
    print("\n" + "="*60)
    print("  🚗  CarpoolAI - Smart Ride Matching")
    print("="*60)
    print("  Open http://localhost:5000 in your browser")
    print("  Seed demo data: POST to /api/seed-demo")
    print("="*60 + "\n")
    app.run(debug=True, host='0.0.0.0', port=5000)
