"""
DATABASE MODELS (SQLAlchemy + SQLite)
=====================================
Why SQLite: Zero setup, file-based, perfect for local development.
Why SQLAlchemy: Python ORM that lets us define tables as classes.

Tables:
- User: app accounts with name, email, password
- Friendship: mutual friend connections (both directions stored)
- TripRequest: a user's ride request with all parameters
- CarpoolMatch: AI-generated match groups
- CarpoolMember: users within a match group
"""

from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from datetime import datetime

db = SQLAlchemy()


class User(UserMixin, db.Model):
    """App user account"""
    __tablename__ = 'users'

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # Relationships
    trip_requests = db.relationship('TripRequest', backref='user', lazy=True)

    def __repr__(self):
        return f'<User {self.username}>'


class Friendship(db.Model):
    """
    Mutual friendship connection.
    When user A adds user B, TWO rows are created (A->B and B->A)
    so querying "all friends of user X" is a simple single query.
    """
    __tablename__ = 'friendships'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    friend_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    status = db.Column(db.String(20), default='pending')  # pending, accepted, rejected
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # Unique constraint: one friendship record per direction
    __table_args__ = (db.UniqueConstraint('user_id', 'friend_id'),)

    user = db.relationship('User', foreign_keys=[user_id], backref='sent_requests')
    friend = db.relationship('User', foreign_keys=[friend_id], backref='received_requests')


class TripRequest(db.Model):
    """
    A user's ride request with all parameters the AI matcher needs:
    - When: date + time window
    - Where from/to: coordinates + address text
    - Car info: has_car, available seats
    - Status: open (waiting for match), matched, cancelled
    """
    __tablename__ = 'trip_requests'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)

    # When
    trip_date = db.Column(db.Date, nullable=False)
    trip_time = db.Column(db.Time, nullable=False)
    flexibility_minutes = db.Column(db.Integer, default=30)  # +/- this many minutes

    # Starting location
    start_address = db.Column(db.String(500), nullable=False)
    start_lat = db.Column(db.Float, nullable=False)
    start_lng = db.Column(db.Float, nullable=False)

    # Destination
    dest_address = db.Column(db.String(500), nullable=False)
    dest_lat = db.Column(db.Float, nullable=False)
    dest_lng = db.Column(db.Float, nullable=False)

    # Car info
    has_car = db.Column(db.Boolean, default=False)
    available_seats = db.Column(db.Integer, default=0)  # only if has_car

    # Status
    status = db.Column(db.String(20), default='open')  # open, matched, cancelled
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'user_id': self.user_id,
            'username': self.user.username if self.user else None,
            'trip_date': self.trip_date.isoformat(),
            'trip_time': self.trip_time.strftime('%H:%M'),
            'flexibility_minutes': self.flexibility_minutes,
            'start_address': self.start_address,
            'start_lat': self.start_lat,
            'start_lng': self.start_lng,
            'dest_address': self.dest_address,
            'dest_lat': self.dest_lat,
            'dest_lng': self.dest_lng,
            'has_car': self.has_car,
            'available_seats': self.available_seats,
            'status': self.status,
            'created_at': self.created_at.isoformat()
        }


class CarpoolMatch(db.Model):
    """
    A matched carpool group created by the AI matcher.
    Contains the driver's trip request and the optimized route.
    """
    __tablename__ = 'carpool_matches'

    id = db.Column(db.Integer, primary_key=True)
    driver_request_id = db.Column(db.Integer, db.ForeignKey('trip_requests.id'), nullable=False)
    match_score = db.Column(db.Float, default=0.0)  # AI confidence score
    route_data = db.Column(db.Text)  # JSON: optimized route from OSRM
    status = db.Column(db.String(20), default='proposed')  # proposed, confirmed, completed
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    driver_request = db.relationship('TripRequest', backref='driver_matches')
    members = db.relationship('CarpoolMember', backref='match', lazy=True, cascade='all, delete-orphan')


class CarpoolMember(db.Model):
    """Individual member within a carpool match group"""
    __tablename__ = 'carpool_members'

    id = db.Column(db.Integer, primary_key=True)
    match_id = db.Column(db.Integer, db.ForeignKey('carpool_matches.id'), nullable=False)
    request_id = db.Column(db.Integer, db.ForeignKey('trip_requests.id'), nullable=False)
    pickup_order = db.Column(db.Integer, default=0)
    status = db.Column(db.String(20), default='pending')  # pending, accepted, rejected

    request = db.relationship('TripRequest', backref='member_matches')


class Notification(db.Model):
    """User notifications for match proposals, confirmations, etc."""
    __tablename__ = 'notifications'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    match_id = db.Column(db.Integer, db.ForeignKey('carpool_matches.id'), nullable=True)
    message = db.Column(db.String(500), nullable=False)
    notification_type = db.Column(db.String(50), default='match')  # match, friend_request, system
    is_read = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    user = db.relationship('User', backref='notifications')
    match = db.relationship('CarpoolMatch', backref='notifications')
