from flask import Blueprint, jsonify, render_template
import requests
from app import db

main = Blueprint('main', __name__)


def search_online(place_name):
    headers = {
        "User-Agent": "LocalScout/1.0 (local travel app; contact@localscout.com)"
    }

    attempts = [
        place_name,
        place_name + ", Georgia",
    ]

    for attempt in attempts:
        url = "https://en.wikipedia.org/api/rest_v1/page/summary/" + attempt.replace(" ", "_")
        response = requests.get(url, headers=headers)
        if response.status_code == 200:
            data = response.json()
            extract = data.get("extract", None)
            if extract and "may refer to" not in extract:
                return extract

    return None

@main.route('/')
def index():
    return render_template('home.html')


@main.route('/place/<string:name>', methods=['GET'])
def get_place(name):
    from app.models import Location

    location = Location.query.filter(
        Location.name.ilike(f'%{name}%')
    ).first()

    if not location:
        return jsonify({"error": "Place not found"}), 404

    if location.history:
        return jsonify({
            "name": location.name,
            "category": location.category,
            "history": location.history,
            "source": "database"
        })

    online_result = search_online(location.name)

    if online_result:
        location.history = online_result
        db.session.commit()
        return jsonify({
            "name": location.name,
            "category": location.category,
            "history": online_result,
            "source": "web (saved to database)"
        })

    return jsonify({
        "name": location.name,
        "category": location.category,
        "history": "No information found.",
        "source": "none"
    })