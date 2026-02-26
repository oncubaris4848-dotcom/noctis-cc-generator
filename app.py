from flask import Flask, render_template, request, jsonify, send_file
from flask_cors import CORS
import random
import datetime
import io
import csv
import requests
import time
from bin_database import get_countries, get_banks, get_card_types, get_bin_list

app = Flask(__name__)
CORS(app)

# ==================== CHECKER API LİSTESİ (LOGİNSİZ) ====================
CHECKERS = {
    'v1': {
        'name': 'Checker V1',
        'url': 'https://www.visatk.com/checker/',
        'charge': '1-4$',
        'support': ['Visa', 'Mastercard', 'Amex']
    },
    'v2': {
        'name': 'Checker V2',
        'url': 'https://checker2.visatk.com/card/ccn1/',
        'charge': '1-4$',
        'support': ['Visa', 'Mastercard', 'Amex']
    },
    'v3': {
        'name': 'Checker V3',
        'url': 'https://sandbox.payate.com/ccn1',
        'charge': '1-4$',
        'support': ['Visa', 'Mastercard', 'Amex']
    },
    'premium': {
        'name': 'Premium Checker',
        'url': 'https://www.visatk.com/PremiumChecker/',
        'charge': 'Random',
        'support': ['Visa', 'Mastercard', 'Amex', 'Discover']
    }
}

# ==================== GENERATOR LİSTESİ ====================
GENERATORS = {
    'vcc1': {
        'name': 'VCC Generator V1',
        'url': 'https://www.visatk.com/vcc/',
        'type': 'Virtual Card'
    },
    'vcc2': {
        'name': 'VCC Generator V2',
        'url': 'https://www.visatk.com/?do=Generate1',
        'type': 'Virtual Card'
    },
    'vcc3': {
        'name': 'VCC Generator V3',
        'url': 'https://www.visatk.com/?do=Generate2',
        'type': 'Virtual Card'
    }
}

def check_single_card(card_data, checker_id='v1'):
    """Belirtilen checker ile kart kontrolü (loginsiz)"""
    try:
        checker = CHECKERS.get(checker_id, CHECKERS['v1'])
        
        headers = {
            'accept': 'application/json, text/javascript, */*; q=0.01',
            'accept-encoding': 'gzip, deflate',
            'accept-language': 'en-GB,en;q=0.9,tr-TR;q=0.8,tr;q=0.7,en-US;q=0.6',
            'content-type': 'application/x-www-form-urlencoded; charset=UTF-8',
            'origin': 'https://visatk.com',
            'referer': 'https://visatk.com/',
            'user-agent': 'Mozilla/5.0 (Linux; Android 9; SM-J701F) AppleWebKit/537.36',
            'x-requested-with': 'XMLHttpRequest',
        }
        
        # API'nin beklediği formatı bulmamız lazım
        # Şimdilik eski formatı deneyelim
        data = {
            'ajax': '1',
            'do': 'check',
            'cclist': card_data
        }
        
        response = requests.post(checker['url'], headers=headers, data=data, timeout=15)
        response_text = response.text.lower()
        
        if 'live' in response_text or '✅' in response_text or 'approved' in response_text:
            return {
                'status': 'LIVE',
                'checker': checker['name'],
                'raw': response_text[:200]
            }
        elif 'dead' in response_text or 'declined' in response_text or '❌' in response_text:
            return {
                'status': 'DEAD',
                'checker': checker['name'],
                'raw': response_text[:200]
            }
        else:
            # Bilinmeyen yanıt, ama yine de kaydedelim
            return {
                'status': 'UNKNOWN',
                'checker': checker['name'],
                'raw': response_text[:200]
            }
            
    except Exception as e:
        return {
            'status': 'ERROR',
            'checker': checker['name'],
            'raw': str(e)
        }

def check_batch_cards(cards, checker_id='v1'):
    """Birden çok kartı kontrol et"""
    results = []
    total = len(cards)
    
    for i, card in enumerate(cards):
        print(f"Checking {i+1}/{total}: {card['full']} with {CHECKERS[checker_id]['name']}")
        
        result = check_single_card(card['full'], checker_id)
        results.append({
            'card': card,
            'check': result
        })
        
        # Rate limit koruması
        time.sleep(0.5)
        
        # Her 10 kartta bir biraz daha bekle
        if (i + 1) % 10 == 0:
            time.sleep(1)
            
    return results

def generate_via_api(country, bank, card_type, count):
    """Generator API'lerini kullanarak kart üret"""
    # Önce kendi generator'ümüzü kullanalım (daha hızlı)
    return CardGenerator.generate_cards(country, bank, card_type, count)

# ==================== KART ÜRETİCİ ====================
class CardGenerator:
    @staticmethod
    def luhn_checksum(card_number):
        def digits_of(n):
            return [int(d) for d in str(n)]
        digits = digits_of(card_number)
        odd_digits = digits[-1::-2]
        even_digits = digits[-2::-2]
        checksum = sum(odd_digits)
        for d in even_digits:
            checksum += sum(digits_of(d * 2))
        return checksum % 10

    @staticmethod
    def generate_card(bin_prefix, length=16):
        card = str(bin_prefix)
        while len(card) < length - 1:
            card += str(random.randint(0, 9))
        checksum = CardGenerator.luhn_checksum(int(card + '0'))
        card += str((10 - checksum) % 10)
        return card

    @staticmethod
    def generate_expiry():
        now = datetime.datetime.now()
        year = now.year + random.randint(1, 4)
        month = random.randint(1, 12)
        return f"{month:02d}|{str(year)[-2:]}"

    @staticmethod
    def generate_cvv(card_type='Visa'):
        if card_type == 'Amex':
            return f"{random.randint(0, 9999):04d}"
        return f"{random.randint(0, 999):03d}"

    @staticmethod
    def generate_cards(country, bank, card_type, count):
        bin_list = get_bin_list(country, bank, card_type)
        if not bin_list:
            return []
        
        cards = []
        for _ in range(count):
            bin_prefix = random.choice(bin_list)
            card_number = CardGenerator.generate_card(bin_prefix)
            expiry = CardGenerator.generate_expiry()
            cvv = CardGenerator.generate_cvv(card_type)
            
            if card_type == 'Amex':
                card_number = card_number[:15]
            
            cards.append({
                'card': card_number,
                'expiry': expiry,
                'cvv': cvv,
                'type': card_type,
                'bin': bin_prefix,
                'full': f"{card_number}|{expiry}|{cvv}"
            })
        
        return cards

# ==================== ROUTES ====================
@app.route('/')
def index():
    countries = get_countries()
    return render_template('index.html', countries=countries, checkers=CHECKERS, generators=GENERATORS)

@app.route('/api/banks/<country>')
def api_banks(country):
    return jsonify({'banks': get_banks(country)})

@app.route('/api/card_types/<country>/<bank>')
def api_card_types(country, bank):
    return jsonify({'card_types': get_card_types(country, bank)})

@app.route('/api/generate', methods=['POST'])
def api_generate():
    data = request.json
    cards = generate_via_api(
        data.get('country'),
        data.get('bank'),
        data.get('card_type'),
        int(data.get('count', 10))
    )
    return jsonify({'cards': cards})

@app.route('/api/check_single', methods=['POST'])
def api_check_single():
    data = request.json
    card_data = data.get('card')
    checker_id = data.get('checker', 'v1')
    result = check_single_card(card_data, checker_id)
    return jsonify(result)

@app.route('/api/check_batch', methods=['POST'])
def api_check_batch():
    data = request.json
    cards = data.get('cards', [])
    checker_id = data.get('checker', 'v1')
    
    if len(cards) > 100:
        return jsonify({'error': 'Max 100 cards at once'}), 400
    
    results = check_batch_cards(cards, checker_id)
    
    live_count = sum(1 for r in results if r['check']['status'] == 'LIVE')
    dead_count = sum(1 for r in results if r['check']['status'] == 'DEAD')
    unknown_count = sum(1 for r in results if r['check']['status'] == 'UNKNOWN')
    error_count = sum(1 for r in results if r['check']['status'] == 'ERROR')
    
    return jsonify({
        'results': results,
        'stats': {
            'total': len(results),
            'live': live_count,
            'dead': dead_count,
            'unknown': unknown_count,
            'error': error_count
        }
    })

@app.route('/api/checkers', methods=['GET'])
def api_checkers():
    """Tüm checker'ların listesini döndür"""
    return jsonify({
        'checkers': CHECKERS,
        'generators': GENERATORS
    })

@app.route('/api/download', methods=['POST'])
def api_download():
    data = request.json
    cards = data.get('cards', [])
    fmt = data.get('format', 'txt')
    include_status = data.get('include_status', False)
    
    output = io.StringIO()
    
    if fmt == 'csv':
        writer = csv.writer(output)
        if include_status:
            writer.writerow(['Card', 'Expiry', 'CVV', 'Type', 'BIN', 'Status', 'Checker'])
            for card in cards:
                status = card.get('check', {}).get('status', 'UNKNOWN')
                checker = card.get('check', {}).get('checker', 'N/A')
                writer.writerow([card['card'], card['expiry'], card['cvv'], card['type'], card['bin'], status, checker])
        else:
            writer.writerow(['Card', 'Expiry', 'CVV', 'Type', 'BIN'])
            for card in cards:
                writer.writerow([card['card'], card['expiry'], card['cvv'], card['type'], card['bin']])
    else:
        for card in cards:
            if include_status and 'check' in card:
                output.write(f"{card['full']} | {card['check']['status']} | {card['check'].get('checker', '')}\n")
            else:
                output.write(f"{card['full']}\n")
    
    output.seek(0)
    return send_file(
        io.BytesIO(output.getvalue().encode('utf-8')),
        mimetype='text/plain' if fmt == 'txt' else 'text/csv',
        as_attachment=True,
        download_name=f"noctis_cards.{fmt}"
    )

if __name__ == '__main__':
    print("🚀 Noctis Generator başlatılıyor...")
    print(f"📋 {len(CHECKERS)} checker, {len(GENERATORS)} generator hazır")
    app.run(debug=True)
