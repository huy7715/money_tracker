"""Search Google Places for food within a user-selected radius."""

import json
import math
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


BASE_URL = 'https://places.googleapis.com/v1'
PHOTO_NAME = re.compile(r'places/[A-Za-z0-9_-]+/photos/[A-Za-z0-9_-]+')
EARTH_RADIUS_KM = 6371.0


class PlacesError(Exception):
    pass


def _request(api_key, path, body=None, fields=None):
    headers = {'X-Goog-Api-Key': api_key}
    if fields:
        headers['X-Goog-FieldMask'] = fields
    data = json.dumps(body).encode('utf-8') if body is not None else None
    if data is not None:
        headers['Content-Type'] = 'application/json'
    try:
        with urlopen(Request(BASE_URL + path, data=data, headers=headers), timeout=8) as response:
            return json.load(response)
    except HTTPError as error:
        if error.code in (401, 403):
            raise PlacesError('Google từ chối truy cập. Kiểm tra API key, billing và Places API (New).') from error
        if error.code == 429:
            raise PlacesError('Google Places đang giới hạn lượt tìm kiếm. Hãy thử lại sau.') from error
        raise PlacesError('Google Places không trả được dữ liệu. Hãy thử tìm kiếm lại.') from error
    except (OSError, URLError, ValueError) as error:
        raise PlacesError('Không kết nối được Google Places. Hãy thử lại.') from error


def _distance_km(origin, destination):
    lat1, lat2 = (math.radians(point['latitude']) for point in (origin, destination))
    delta_lon = math.radians(destination['longitude'] - origin['longitude'])
    a = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(delta_lon / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(min(a, 1)))


def _vnd(value):
    if not value or value.get('currencyCode') != 'VND':
        return None
    try:
        units = int(value.get('units', '0'))
        return units if units >= 0 else None
    except (ValueError, TypeError):
        return None


def search(api_key, dish, address, coordinates, radius_km, max_price):
    center = coordinates
    matched_address = None
    if center is None:
        matches = _request(api_key, '/places:searchText', {
            'textQuery': address, 'languageCode': 'vi', 'regionCode': 'VN', 'pageSize': 1,
        }, 'places.location,places.formattedAddress').get('places', [])
        if not matches or 'location' not in matches[0]:
            raise PlacesError('Không tìm thấy địa chỉ. Hãy nhập khu vực khác hoặc dùng vị trí hiện tại.')
        center = matches[0]['location']
        matched_address = matches[0].get('formattedAddress')

    # Google accepts a circular bias for text searches. Enforce the cutoff on returned places.
    payload = _request(api_key, '/places:searchText', {
        'textQuery': dish,
        'languageCode': 'vi',
        'regionCode': 'VN',
        'pageSize': 20,
        'locationBias': {'circle': {'center': center, 'radius': radius_km * 1000}},
    }, 'places.id,places.displayName,places.formattedAddress,places.location,'
       'places.priceRange,places.priceLevel,places.photos,places.businessStatus,places.attributions')

    results = []
    for place in payload.get('places', []):
        if not place.get('location') or not place.get('id') or place.get('businessStatus') == 'CLOSED_PERMANENTLY':
            continue
        distance = _distance_km(center, place['location'])
        if distance > radius_km:
            continue
        price_range = place.get('priceRange') or {}
        start_price = _vnd(price_range.get('startPrice'))
        end_price = _vnd(price_range.get('endPrice'))
        if max_price is not None and (end_price is None or end_price > max_price):
            continue
        photos = place.get('photos') or []
        photo = photos[0] if photos and PHOTO_NAME.fullmatch(photos[0].get('name', '')) else None
        results.append({
            'id': place['id'],
            'name': place.get('displayName', {}).get('text', 'Quán ăn'),
            'address': place.get('formattedAddress', ''),
            'distance_km': distance,
            'start_price': start_price,
            'end_price': end_price,
            'price_level': place.get('priceLevel'),
            'photo': photo,
            'attributions': place.get('attributions', []),
        })
    results.sort(key=lambda place: place['distance_km'])
    return matched_address, results[:12]


def photo_url(api_key, name):
    if not PHOTO_NAME.fullmatch(name):
        raise PlacesError('Tên ảnh không hợp lệ.')
    data = _request(api_key, f'/{name}/media?maxWidthPx=560&skipHttpRedirect=true')
    uri = data.get('photoUri', '')
    if urlsplit(uri).scheme != 'https' or not (urlsplit(uri).hostname or '').endswith('.googleusercontent.com'):
        raise PlacesError('Google không trả được ảnh.')
    return uri
