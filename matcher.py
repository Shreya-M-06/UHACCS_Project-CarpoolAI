"""
AI MATCHING ENGINE
==================
This is the brain of the app. It matches trip requests using a multi-stage
filtering and scoring pipeline:

STAGE 1 - MUTUAL FRIENDS FILTER:
    Only consider users who are mutual friends on the app.
    This ensures safety and trust in carpooling.

STAGE 2 - DATE/TIME PROXIMITY:
    Requests must be on the same date and within each other's
    flexibility window (e.g., ±30 minutes).

STAGE 3 - DESTINATION PROXIMITY:
    Calculate haversine distance between destinations.
    Must be within a configurable radius (default 5km).
    Closer destinations score higher.

STAGE 4 - ORIGIN PROXIMITY:
    Score by how close starting locations are.
    Closer origins = less detour for the driver.

STAGE 5 - CAR MATCHING:
    Pair riders (no car) with drivers (has car).
    Check seat availability vs group size.

STAGE 6 - ROUTE OPTIMIZATION:
    Use OSRM (free routing API) to calculate the most
    efficient pickup route for the driver.

Uses: geopy (distance calc), requests (OSRM API), datetime (time matching)
"""

import json
import math
import requests as http_requests
from datetime import datetime, timedelta
from geopy.distance import geodesic
from models import db, User, Friendship, TripRequest, CarpoolMatch, CarpoolMember, Notification


# ─── Configuration ───────────────────────────────────────────────────
MAX_DESTINATION_RADIUS_KM = 8.0    # Max km between destinations
MAX_ORIGIN_RADIUS_KM = 15.0        # Max km between starting points
TIME_WEIGHT = 0.25                  # How much time proximity matters
DEST_WEIGHT = 0.35                  # How much destination proximity matters
ORIGIN_WEIGHT = 0.25                # How much origin proximity matters
FRIEND_CLOSENESS_WEIGHT = 0.15      # Bonus for closer friend connections


def haversine_km(lat1, lon1, lat2, lon2):
    """
    Calculate distance between two GPS coordinates in kilometers.
    Uses geopy's geodesic for accuracy (accounts for Earth's ellipsoid shape).
    """
    return geodesic((lat1, lon1), (lat2, lon2)).kilometers


def time_difference_minutes(time1, time2):
    """Calculate absolute difference between two time objects in minutes."""
    dt1 = datetime.combine(datetime.today(), time1)
    dt2 = datetime.combine(datetime.today(), time2)
    diff = abs((dt1 - dt2).total_seconds()) / 60
    return diff


def get_mutual_friends(user_id):
    """
    Get all mutual (accepted) friends of a user.
    Returns list of friend user IDs.
    """
    friendships = Friendship.query.filter_by(
        user_id=user_id,
        status='accepted'
    ).all()
    return [f.friend_id for f in friendships]


def get_osrm_route(coordinates):
    """
    Get optimized route from OSRM (Open Source Routing Machine).
    OSRM is 100% free and uses OpenStreetMap data.

    Args:
        coordinates: list of (lng, lat) tuples in order

    Returns:
        dict with route geometry, distance, duration, or None on failure
    """
    if len(coordinates) < 2:
        return None

    # Format: lng,lat;lng,lat;...
    coord_str = ';'.join([f"{lng},{lat}" for lng, lat in coordinates])
    url = f"http://router.project-osrm.org/route/v1/driving/{coord_str}"

    params = {
        'overview': 'full',
        'geometries': 'geojson',
        'steps': 'true'
    }

    try:
        resp = http_requests.get(url, params=params, timeout=10)
        data = resp.json()
        if data.get('code') == 'Ok' and data.get('routes'):
            route = data['routes'][0]
            return {
                'geometry': route['geometry'],
                'distance_km': route['distance'] / 1000,
                'duration_minutes': route['duration'] / 60,
                'legs': [{
                    'distance_km': leg['distance'] / 1000,
                    'duration_minutes': leg['duration'] / 60
                } for leg in route['legs']]
            }
    except Exception as e:
        print(f"OSRM route error: {e}")

    return None


def get_osrm_trip_optimized(coordinates):
    """
    Use OSRM Trip service to find the most efficient order
    to visit all waypoints (like a traveling salesman solution).

    The first coordinate is fixed as the start (driver's origin).
    The last coordinate is fixed as the end (shared destination area).
    Middle waypoints (passenger pickups) are optimized.
    """
    if len(coordinates) < 2:
        return None

    coord_str = ';'.join([f"{lng},{lat}" for lng, lat in coordinates])
    url = f"http://router.project-osrm.org/trip/v1/driving/{coord_str}"

    params = {
        'source': 'first',
        'destination': 'last',
        'roundtrip': 'false',
        'overview': 'full',
        'geometries': 'geojson',
        'steps': 'true'
    }

    try:
        resp = http_requests.get(url, params=params, timeout=10)
        data = resp.json()
        if data.get('code') == 'Ok' and data.get('trips'):
            trip = data['trips'][0]
            waypoint_order = [wp['waypoint_index'] for wp in data.get('waypoints', [])]
            return {
                'geometry': trip['geometry'],
                'distance_km': trip['distance'] / 1000,
                'duration_minutes': trip['duration'] / 60,
                'waypoint_order': waypoint_order,
                'legs': [{
                    'distance_km': leg['distance'] / 1000,
                    'duration_minutes': leg['duration'] / 60
                } for leg in trip['legs']]
            }
    except Exception as e:
        print(f"OSRM trip optimization error: {e}")

    # Fallback to simple route
    return get_osrm_route(coordinates)


def score_match(driver_request, rider_request):
    """
    Score how well two trip requests match on a 0-100 scale.

    Factors:
    - Time proximity (25%): closer departure times = higher score
    - Destination proximity (35%): closer destinations = higher score
    - Origin proximity (25%): closer starting points = higher score
    - Social closeness (15%): mutual friends bonus
    """
    score = 0.0

    # ── Time Score (0-100) ──
    time_diff = time_difference_minutes(driver_request.trip_time, rider_request.trip_time)
    max_flex = max(driver_request.flexibility_minutes, rider_request.flexibility_minutes)
    if time_diff > max_flex:
        return 0  # Outside flexibility window, no match
    time_score = max(0, 100 * (1 - time_diff / max(max_flex, 1)))

    # ── Destination Score (0-100) ──
    dest_dist = haversine_km(
        driver_request.dest_lat, driver_request.dest_lng,
        rider_request.dest_lat, rider_request.dest_lng
    )
    if dest_dist > MAX_DESTINATION_RADIUS_KM:
        return 0  # Destinations too far apart
    dest_score = max(0, 100 * (1 - dest_dist / MAX_DESTINATION_RADIUS_KM))

    # ── Origin Score (0-100) ──
    origin_dist = haversine_km(
        driver_request.start_lat, driver_request.start_lng,
        rider_request.start_lat, rider_request.start_lng
    )
    if origin_dist > MAX_ORIGIN_RADIUS_KM:
        return 0  # Origins too far apart
    origin_score = max(0, 100 * (1 - origin_dist / MAX_ORIGIN_RADIUS_KM))

    # ── Social Score (0-100) ──
    # Base 80 for being mutual friends (required), bonus if they share more friends
    social_score = 80  # baseline for mutual friends

    # ── Weighted Total ──
    score = (
        TIME_WEIGHT * time_score +
        DEST_WEIGHT * dest_score +
        ORIGIN_WEIGHT * origin_score +
        FRIEND_CLOSENESS_WEIGHT * social_score
    )

    return round(score, 2)


def find_matches_for_request(request_id):
    """
    MAIN MATCHING PIPELINE
    ======================
    Given a trip request, find compatible carpool matches.

    Pipeline:
    1. Get the request and user's mutual friends
    2. Find open requests from mutual friends on the same date
    3. Score each potential match
    4. Group riders with best-matching drivers
    5. Optimize route via OSRM
    6. Create match records and send notifications

    Returns: list of created CarpoolMatch objects
    """
    target_request = TripRequest.query.get(request_id)
    if not target_request:
        return []

    user_id = target_request.user_id
    mutual_friend_ids = get_mutual_friends(user_id)

    if not mutual_friend_ids:
        return []

    # ── Stage 1 & 2: Get friend requests on same date ──
    candidate_requests = TripRequest.query.filter(
        TripRequest.user_id.in_(mutual_friend_ids),
        TripRequest.trip_date == target_request.trip_date,
        TripRequest.status == 'open',
        TripRequest.id != request_id
    ).all()

    if not candidate_requests:
        return []

    # ── Stage 3, 4, 5: Score all candidates ──
    scored_candidates = []
    for candidate in candidate_requests:
        score = score_match(target_request, candidate)
        if score > 0:
            scored_candidates.append((candidate, score))

    # Sort by score (highest first)
    scored_candidates.sort(key=lambda x: x[1], reverse=True)

    if not scored_candidates:
        return []

    # ── Stage 6: Group into carpool matches ──
    matches_created = []

    # Case A: Current user HAS a car → they're the driver, find riders
    if target_request.has_car and target_request.available_seats > 0:
        riders = [(c, s) for c, s in scored_candidates if not c.has_car]
        if riders:
            match = create_carpool_match(
                driver_request=target_request,
                rider_candidates=riders,
                max_riders=target_request.available_seats
            )
            if match:
                matches_created.append(match)

    # Case B: Current user NEEDS a ride → find drivers
    if not target_request.has_car:
        drivers = [(c, s) for c, s in scored_candidates if c.has_car and c.available_seats > 0]
        for driver_req, score in drivers:
            # Check if this driver already has a full car in existing matches
            existing_members = CarpoolMember.query.join(CarpoolMatch).filter(
                CarpoolMatch.driver_request_id == driver_req.id,
                CarpoolMatch.status != 'cancelled'
            ).count()
            if existing_members < driver_req.available_seats:
                match = create_carpool_match(
                    driver_request=driver_req,
                    rider_candidates=[(target_request, score)],
                    max_riders=driver_req.available_seats - existing_members
                )
                if match:
                    matches_created.append(match)
                    break  # One match is enough for a rider

    # Case C: Both have cars → still suggest carpooling if scores are high
    if target_request.has_car:
        other_drivers = [(c, s) for c, s in scored_candidates if c.has_car and s > 70]
        for other_req, score in other_drivers[:2]:  # Max 2 suggestions
            # Suggest the one with more seats as driver
            if target_request.available_seats >= other_req.available_seats:
                drv, rdr = target_request, other_req
            else:
                drv, rdr = other_req, target_request
            match = create_carpool_match(
                driver_request=drv,
                rider_candidates=[(rdr, score)],
                max_riders=drv.available_seats
            )
            if match:
                matches_created.append(match)
                break

    return matches_created


def create_carpool_match(driver_request, rider_candidates, max_riders):
    """
    Create a CarpoolMatch with optimized route.

    1. Select top riders that fit in the car
    2. Build waypoints: driver start → rider pickups → destination
    3. Call OSRM to optimize the pickup route
    4. Save match + members + notifications to database
    """
    # Select riders up to seat limit
    selected_riders = rider_candidates[:max_riders]

    if not selected_riders:
        return None

    # ── Build waypoints for route optimization ──
    waypoints = []

    # Start: driver's origin
    waypoints.append((driver_request.start_lng, driver_request.start_lat))

    # Middle: rider pickup points
    for rider_req, _ in selected_riders:
        waypoints.append((rider_req.start_lng, rider_req.start_lat))

    # End: driver's destination (representative for the group)
    waypoints.append((driver_request.dest_lng, driver_request.dest_lat))

    # ── Get optimized route from OSRM ──
    route_data = None
    if len(waypoints) >= 2:
        if len(waypoints) > 3:
            route_data = get_osrm_trip_optimized(waypoints)
        else:
            route_data = get_osrm_route(waypoints)

    # ── Calculate overall match score ──
    avg_score = sum(s for _, s in selected_riders) / len(selected_riders)

    # ── Create database records ──
    match = CarpoolMatch(
        driver_request_id=driver_request.id,
        match_score=avg_score,
        route_data=json.dumps(route_data) if route_data else None,
        status='proposed'
    )
    db.session.add(match)
    db.session.flush()  # Get the match ID

    # Add members
    for idx, (rider_req, score) in enumerate(selected_riders):
        member = CarpoolMember(
            match_id=match.id,
            request_id=rider_req.id,
            pickup_order=idx + 1,
            status='pending'
        )
        db.session.add(member)

        # Update rider's request status
        rider_req.status = 'matched'

        # ── Notify the rider ──
        notif = Notification(
            user_id=rider_req.user_id,
            match_id=match.id,
            message=f"🚗 Carpool match found! {driver_request.user.username} can give you a ride to {driver_request.dest_address[:50]}. Match score: {score:.0f}%",
            notification_type='match'
        )
        db.session.add(notif)

    # Update driver's request status
    driver_request.status = 'matched'

    # ── Notify the driver ──
    rider_names = ', '.join([r.user.username for r, _ in selected_riders])
    notif = Notification(
        user_id=driver_request.user_id,
        match_id=match.id,
        message=f"🚗 Carpool match! You can pick up {rider_names} on your way to {driver_request.dest_address[:50]}. Avg match: {avg_score:.0f}%",
        notification_type='match'
    )
    db.session.add(notif)

    db.session.commit()
    return match


def run_global_matching():
    """
    Run matching across ALL open requests.
    Called periodically or on-demand to find new matches.
    Returns count of new matches created.
    """
    open_requests = TripRequest.query.filter_by(status='open').order_by(TripRequest.created_at).all()
    total_matches = 0

    for request in open_requests:
        # Re-check status (may have been matched by a previous iteration)
        db.session.refresh(request)
        if request.status == 'open':
            matches = find_matches_for_request(request.id)
            total_matches += len(matches)

    return total_matches
