# =========================================
# IMPORTS
# =========================================
from flask import Flask, render_template, request, redirect, url_for, flash, session
import sqlite3
import hashlib
import pandas as pd
import requests
from collections import defaultdict
from datetime import datetime, timedelta
import os
import matplotlib
matplotlib.use('Agg')  
import matplotlib.pyplot as plt
import io
import base64
from flask_mail import Mail, Message
import time
import requests
import sqlite3
from datetime import datetime
from sklearn.linear_model import LinearRegression
import numpy as np
# =========================================
# FLASK APP CONFIG
# =========================================
app = Flask(__name__)
app.secret_key = "supersecretkey"  # required for sessions and flash

# Flask-Mail configuration (using Gmail)
app.config.update(
    MAIL_SERVER='smtp.gmail.com',
    MAIL_PORT=587,
    MAIL_USE_TLS=True,
    MAIL_USE_SSL=False,
    MAIL_USERNAME='seerambhuvana6@gmail.com',
    MAIL_PASSWORD='mzvtyitqeijvqjxr',
    MAIL_DEFAULT_SENDER='seerambhuvana6@gmail.com'
)

mail = Mail(app)
def send_profit_alert(user_email, coin_name, change_percent):
    from flask_mail import Message

    msg = Message(
        subject="🚨 Crypto Profit Alert",
        recipients=[user_email]
    )

    msg.body = f"""
Alert!

Your {coin_name} profit changed by {change_percent:.2f}%.

Please check your dashboard.

- Crypto Tracker
"""
    mail.send(msg)

# =========================================
# DATABASE UTILITIES
# =========================================
def init_db():
    conn = sqlite3.connect("users.db")
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT UNIQUE,
            password TEXT
        )
    """)
    conn.commit()
    conn.close()

def hash_password(password):
    return hashlib.sha256(password.encode()).hexdigest()

init_db()

# ===== CREATE PORTFOLIO TABLE IF MISSING =====
conn = sqlite3.connect("users.db")
cursor = conn.cursor()

cursor.execute("""
CREATE TABLE IF NOT EXISTS portfolio (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT,
    coin TEXT,
    buy_price REAL,
    quantity REAL
)
""")

conn.commit()
conn.close()
# ==============================================


# =========================================
# CRYPTO DATA CONFIG
# =========================================
COINS = {
    "bitcoin": "Bitcoin",
    "ethereum": "Ethereum",
    "ripple": "Ripple",
    "litecoin": "Litecoin"
}
DAYS = 90
CURRENCY = "inr"
CSV_FILE = "crypto_all_data.csv"

# =========================================
# FETCH AND CACHE CRYPTO DATA
# =========================================
def fetch_crypto_data():
    """Fetch latest crypto data from CoinGecko API"""
    all_rows = []
    daily_percent_change = defaultdict(dict)

    for coin_id, coin_name in COINS.items():
        try:
            url = f"https://api.coingecko.com/api/v3/coins/{coin_id}/market_chart"
            params = {"vs_currency": CURRENCY, "days": DAYS}
            data = requests.get(url, params=params, timeout=10).json()
            if "prices" not in data:
                continue
            prices = data["prices"]

            daily_prices = defaultdict(list)
            for t, p in prices:
                d = datetime.fromtimestamp(t / 1000).date()
                daily_prices[d].append(p)

            prev_close = None
            for d in sorted(daily_prices):
                day_prices = daily_prices[d]
                close_p = day_prices[-1]
                pct = ((close_p - prev_close)/prev_close * 100) if prev_close else 0.0
                all_rows.append([str(d), coin_name, round(pct,2)])
                if prev_close is not None:
                    daily_percent_change[d][coin_name] = round(pct,2)
                prev_close = close_p

        except Exception as e:
            print(f"Error fetching {coin_name}:", e)
            continue

    if not all_rows:
        return None

    df = pd.DataFrame(all_rows, columns=["Date","Coin","PercentChange"])
    df["Date"] = pd.to_datetime(df["Date"])
    return df

def load_crypto_data():
    """Load crypto data from CSV or fetch from API if missing/outdated"""
    if os.path.exists(CSV_FILE):
        try:
            df = pd.read_csv(CSV_FILE)
            df["Date"] = pd.to_datetime(df["Date"], errors="coerce")
            df = df[df["Coin"].notna()]
            if (datetime.now().date() - df["Date"].max().date()) <= timedelta(days=1):
                print("Loaded crypto data from CSV")
                return df
        except Exception as e:
            print("CSV invalid or missing, fetching new data...", e)


    # Fetch new data and save CSV
    df = fetch_crypto_data()
    if df is not None:
        df.to_csv(CSV_FILE, index=False)
        print("Fetched new crypto data and saved to CSV")
    return df
def calculate_profit(buy_price, current_price, quantity):
    total_investment = buy_price * quantity
    current_value = current_price * quantity

    profit_percent = ((current_price - buy_price) / buy_price) * 100

    return total_investment, current_value, round(profit_percent, 2)
# ==========================
# PREDICTION FUNCTIONS
# ==========================
def predict_price(coin_id, days=90):
    try:
        url = f"https://api.coingecko.com/api/v3/coins/{coin_id}/market_chart"
        params = {"vs_currency": "inr", "days": str(days)}
        response = requests.get(url, params=params, timeout=10)
        data = response.json()

        if "prices" not in data:
            return 0

        prices = [p[1] for p in data["prices"]]
        X = np.arange(len(prices)).reshape(-1,1)
        y = np.array(prices)
        model = LinearRegression()
        model.fit(X, y)

        next_day = np.array([[len(prices)]])
        prediction = model.predict(next_day)
        return round(float(prediction[0]), 2)
    except Exception as e:
        print(f"Prediction error for {coin_id}: {e}")
        return 0

def trading_signal(predicted, current):
    if current == 0:
        return "HOLD 🟡"
    diff = ((predicted - current) / current) * 100
    if diff > 3:
        return "BUY 🟢"
    elif diff < -3:
        return "SELL 🔴"
    else:
        return "HOLD 🟡"
# =========================================
# AUTHENTICATION ROUTES
# =========================================
@app.route("/", methods=["GET", "POST"])
@app.route("/login", methods=["GET", "POST"])
def login():
    print("LOGIN PAGE LOADED")
    if request.method == "POST":
        email = request.form["email"]
        password = hash_password(request.form["password"])

        conn = sqlite3.connect("users.db")
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM users WHERE email=? AND password=?", (email, password))
        user = cursor.fetchone()
        conn.close()

        if user:
            session["user"] = email
            return render_template("login_success.html")
        else:
            flash("User does not exist or incorrect password!")

    return render_template("login.html")

@app.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "POST":
        email = request.form["email"]
        password = hash_password(request.form["password"])
        conn = sqlite3.connect("users.db")
        cursor = conn.cursor()

        cursor.execute("SELECT * FROM users WHERE email=?", (email,))
        if cursor.fetchone():
            conn.close()
            flash("Email already exists!")
            return redirect(url_for("signup"))

        cursor.execute("INSERT INTO users (email, password) VALUES (?,?)", (email, password))
        conn.commit()
        conn.close()
        flash("Account created successfully! Please login.")
        return redirect(url_for("login"))

    return render_template("signup.html")


@app.route("/forgot-password", methods=["GET", "POST"]) 

def forgot_password():
    if request.method == "POST":
        email = request.form["email"]
        conn = sqlite3.connect("users.db")
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM users WHERE email=?", (email,))
        user = cursor.fetchone()
        conn.close()

        if user:
            import random
            import string
            import time

            otp = ''.join(random.choices(string.digits, k=6))
            session['reset_email'] = email
            session['reset_otp'] = otp
            session['otp_time'] = time.time()   # ✅ ADD THIS LINE

            # Send email with OTP
            msg = Message("Your Password Reset Code", recipients=[email])
            msg.body = f"Your password reset code is: {otp}\nUse this code to reset your password."
            try:
                mail.send(msg)
                flash("A reset code has been sent to your email.")
            except Exception as e:
                print("Email error:", e)
                flash("Failed to send email. Check server/email config.")

            return redirect(url_for("reset_password"))
        else:
            flash("Email not found.")
    return render_template("forgot_password.html")

@app.route("/reset-password", methods=["GET","POST"])

def reset_password():
    print("RESET PAGE LOADED")

    if "reset_email" not in session:
        return redirect(url_for("login"))
    
    if request.method == "POST":
        entered_otp = request.form["otp"]
        new_password = request.form["new_password"]
        confirm_password = request.form["confirm_password"]

        # 🔐 Check OTP expiry (60 seconds)
        otp_time = session.get("otp_time")

        if not otp_time or time.time() - otp_time > 60:
            flash("OTP expired! Please request a new one.", "error")
            return redirect(url_for("forgot_password"))

        if entered_otp != session.get("reset_otp"):
            flash("Invalid OTP!", "error")
            return redirect(url_for("reset_password"))

        if new_password != confirm_password:
            flash("Passwords do not match!", "error")
            return redirect(url_for("reset_password"))

        # Update password
        hashed_password = hash_password(new_password)

        conn = sqlite3.connect("users.db")
        cursor = conn.cursor()
        cursor.execute("UPDATE users SET password=? WHERE email=?",
                       (hashed_password, session.get("reset_email")))
        conn.commit()
        conn.close()

        session.clear()

        flash("Password reset successful!", "success")
        return redirect(url_for("login"))

    return render_template("reset_password.html")

@app.route("/cancel-reset")
def cancel_reset():
    session.clear()   # cleaner
    return redirect(url_for("login"))

@app.route("/logout")
def logout():
    session.pop("user", None)
    return redirect(url_for("login"))

@app.route("/dashboard", methods=["GET", "POST"])
def dashboard():

    if "user" not in session:
        return redirect(url_for("login"))

    email = session["user"]

    coin_ids = ["bitcoin", "ethereum", "ripple", "litecoin"]
    live_prices = {}

    # ============================
    # FETCH LIVE MARKET DATA
    # ============================
    try:
        url = "https://api.coingecko.com/api/v3/simple/price"
        params = {
            "ids": ",".join(coin_ids),
            "vs_currencies": "inr",
            "include_24hr_change": "true"
        }

        response = requests.get(url, params=params, timeout=5)
        response.raise_for_status()
        data = response.json()

        for coin in coin_ids:
            if coin in data:
                live_prices[coin] = {
                    "price": data[coin]["inr"],
                    "change": data[coin].get("inr_24h_change", 0)
                }

    except Exception as e:
        print("Live price error:", e)

    conn = sqlite3.connect("users.db")
    cursor = conn.cursor()

    # ============================
    # SAVE NEW INVESTMENT
    # ============================
    if request.method == "POST":

        coin = request.form["coin"]
        quantity = float(request.form["quantity"])

        try:
            url = "https://api.coingecko.com/api/v3/simple/price"
            params = {"ids": coin, "vs_currencies": "inr"}
            response = requests.get(url, params=params, timeout=5)
            response.raise_for_status()
            data = response.json()
            buy_price = data.get(coin, {}).get("inr", 0)
        except:
            buy_price = 0

        cursor.execute("""
            INSERT INTO portfolio (email, coin, buy_price, quantity)
            VALUES (?, ?, ?, ?)
        """, (email, coin, buy_price, quantity))

        conn.commit()

    # ============================
    # FETCH PORTFOLIO
    # ============================
    cursor.execute("""
        SELECT id, coin, buy_price, quantity
        FROM portfolio
        WHERE email=?
    """, (email,))

    rows = cursor.fetchall()

    total_investment = 0
    current_value = 0
    prices = {}

    portfolio_coins = list(set([row[1] for row in rows]))

    # ============================
    # FETCH PORTFOLIO LIVE PRICES
    # ============================
    if portfolio_coins:
        try:
            url = "https://api.coingecko.com/api/v3/simple/price"
            params = {
                "ids": ",".join(portfolio_coins),
                "vs_currencies": "inr"
            }

            response = requests.get(url, params=params, timeout=5)
            response.raise_for_status()
            data = response.json()

            for coin in portfolio_coins:
                prices[coin] = data.get(coin, {}).get("inr", 0)

        except Exception as e:
            print("Portfolio price fetch error:", e)
    # ============================
    # PREDICTED PRICES 
    # ============================
    predicted_prices = {coin: prices.get(coin, 0) for coin in portfolio_coins}

    # ============================
    # COMPUTE TRADING SIGNALS
    # ============================
    signals = {}
    def trading_signal(predicted, current):
        if current == 0:
            return "N/A" 
        diff = ((predicted - current) / current) * 100
        if diff > 1:
            return "Buy"
        elif diff < -1:
            return "Sell"
        else:
            return "Hold"

    for coin in portfolio_coins:
        predicted_price = predicted_prices.get(coin, prices.get(coin, 0))
        current_price = prices.get(coin, 0)
        signals[coin] = trading_signal(predicted_price, current_price)

    # ============================
    # CALCULATE TOTALS
    # ============================
    for id, coin, buy_price, quantity in rows:
        total_investment += buy_price * quantity
        current_value += prices.get(coin, 0) * quantity

    total_profit = current_value - total_investment

    if total_investment > 0:
        profit_percent = (total_profit / total_investment) * 100
    else:
        profit_percent = 0

    # ============================
    # EMAIL ALERT (5% CHANGE)
    # ============================
    previous_profit = session.get("previous_profit")

    if previous_profit is not None and total_investment > 0:

        change_percent = ((total_profit - previous_profit) / total_investment) 

        if abs(change_percent) >= 1:
            send_profit_alert(email, "Portfolio", round(change_percent, 2))

    session["previous_profit"] = total_profit

    # ============================
    # PREPARE PORTFOLIO TABLE
    # ============================
    portfolio_data = []

    for id, coin, buy_price, quantity in rows:
        current_price = prices.get(coin, 0)
        investment = buy_price * quantity
        value = current_price * quantity
        profit = value - investment

        profit_percent_coin = (profit / investment) * 100 if investment > 0 else 0

        portfolio_data.append({
            "id": id,
            "coin": coin,
            "buy_price": buy_price,
            "quantity": quantity,
            "current_price": current_price,
            "investment": round(investment, 2),
            "value": round(value, 2),
            "profit": round(profit, 2),
            "profit_percent": round(profit_percent_coin, 2)
        })

    # ============================
    # SIMPLE BAR CHART
    # ============================
    plt.figure()
    plt.bar(["Investment", "Current Value"], [total_investment, current_value])
    plt.title("Portfolio Comparison")

    img = io.BytesIO()
    plt.savefig(img, format="png")
    img.seek(0)
    chart_url = base64.b64encode(img.getvalue()).decode()
    plt.close()

    conn.close()

    return render_template(
        "dashboard.html",
        total_investment=round(total_investment, 2),
        current_value=round(current_value, 2),
        profit_percent=round(profit_percent, 2),
        chart_url=chart_url,
        current_date=datetime.now().strftime("%d %B %Y"),
        live_prices=live_prices,
        portfolio_data=portfolio_data
    )

@app.route("/delete/<int:id>")
def delete_investment(id):
    if "user" not in session:
        return redirect(url_for("login"))

    conn = sqlite3.connect("users.db")
    cursor = conn.cursor()
    cursor.execute("DELETE FROM portfolio WHERE id=?", (id,))
    conn.commit()
    conn.close()

    return redirect(url_for("dashboard"))

@app.route("/graphs")
def graphs():

    if "user" not in session:
        return redirect(url_for("login"))

    def get_90day_data(coin):
        url = f"https://api.coingecko.com/api/v3/coins/{coin}/market_chart"
        params = {
            "vs_currency": "inr",
            "days": "90"
        }

        try:
            response = requests.get(url, params=params)
            data = response.json()

            prices = data["prices"]

            dates = [
                datetime.fromtimestamp(p[0]/1000).strftime("%d %b")
                for p in prices
            ]

            values = [p[1] for p in prices]

            return dates, values

        except:
            return [], []

    btc_dates, btc_values = get_90day_data("bitcoin")
    eth_dates, eth_values = get_90day_data("ethereum")
    xrp_dates, xrp_values = get_90day_data("ripple")
    ltc_dates, ltc_values = get_90day_data("litecoin")

    return render_template(
        "graphs.html",
        btc_dates=btc_dates,
        btc_values=btc_values,
        eth_dates=eth_dates,
        eth_values=eth_values,
        xrp_dates=xrp_dates,
        xrp_values=xrp_values,
        ltc_dates=ltc_dates,
        ltc_values=ltc_values
    )
@app.route("/predict")
def predict():
    if "user" not in session:
        return redirect(url_for("login"))

    coin_ids = ["bitcoin", "ethereum", "ripple", "litecoin"]
    predictions = {}
    signals = {}
    live_prices = {}

    # Fetch live prices
    try:
        url = "https://api.coingecko.com/api/v3/simple/price"
        params = {"ids": ",".join(coin_ids), "vs_currencies": "inr"}
        data = requests.get(url, params=params, timeout=5).json()
        for coin in coin_ids:
            live_prices[coin] = data.get(coin, {}).get("inr", 0)
    except:
        pass

    # Predict and generate signals
    for coin in coin_ids:
        predicted_price = predict_price(coin)
        current_price = live_prices.get(coin, 0)
        signal = trading_signal(predicted_price, current_price)
        predictions[coin] = predicted_price
        signals[coin] = signal


    return render_template(
        "predict.html",
        live_prices=live_prices,
        predictions=predictions,
        signals=signals,
        current_date=datetime.now().strftime("%d %B %Y")
    )
# ============================
# CALCULATOR ROUTE
# ============================
@app.route("/calculator", methods=["GET", "POST"])
def calculator():
    if "user" not in session:
        return redirect(url_for("login"))

    df = load_crypto_data()
    if df is None:
        flash("Crypto data unavailable. Please try again later.")
        return render_template("calculator.html", coins=list(COINS.values()))

    returns_df = df.pivot_table(index="Date", columns="Coin", values="PercentChange")
    avg_return = returns_df.mean()
    volatility = returns_df.std()

    allocations = None
    expected_profit = None
    allocation_img = None
    risk_return_img = None

    if request.method == "POST":
        total_investment = float(request.form["total_investment"])
        mode = request.form.get("mode")
        portfolio_weights = {}

        # ============================
        # MANUAL / AUTO PORTFOLIO LOGIC
        # ============================
        if mode == "manual":
            for coin in avg_return.index:
                weight = float(request.form.get(f"weight_{coin}", 0))
                portfolio_weights[coin] = weight
            if round(sum(portfolio_weights.values()),2) != 1.0:
                flash("Weights must sum to 1.0")
                return redirect(url_for("calculator"))
        else:
            goal = request.form.get("goal")
            auto_type = request.form.get("auto_type", "single")

            if goal == "max_return":
                best_coin = avg_return.idxmax()
                if auto_type == "single":
                    portfolio_weights = {coin: 1.0 if coin == best_coin else 0.0 for coin in avg_return.index}
                else:
                    positive_returns = avg_return.clip(lower=0)
                    total = positive_returns.sum()
                    portfolio_weights = {coin: (positive_returns[coin]/total if total>0 else 1/len(avg_return)) for coin in avg_return.index}

            elif goal == "min_risk":
                safest_coin = volatility.idxmin()
                if auto_type == "single":
                    portfolio_weights = {coin: 1.0 if coin == safest_coin else 0.0 for coin in avg_return.index}
                else:
                    inv_vol = 1 / volatility.replace(0, 1e-8)
                    total = inv_vol.sum()
                    portfolio_weights = {coin: inv_vol[coin]/total for coin in avg_return.index}

            elif goal == "balanced":
                risk_adjusted = avg_return / volatility.replace(0,1e-8)
                if auto_type == "single":
                    best_coin = risk_adjusted.idxmax()
                    portfolio_weights = {coin: 1.0 if coin == best_coin else 0.0 for coin in avg_return.index}
                else:
                    total_ra = risk_adjusted.sum()
                    portfolio_weights = {coin: risk_adjusted[coin]/total_ra for coin in avg_return.index}

        # ============================
        # CALCULATE ALLOCATIONS
        # ============================
        allocations = {}
        expected_profit = 0
        for coin, weight in portfolio_weights.items():
            amount = total_investment * weight
            coin_return = avg_return[coin]
            profit = amount * (coin_return / 100)
            expected_profit += profit
            allocations[coin] = {
                "amount": round(amount,2),
                "weight": round(weight*100,1),
                "daily_return": round(coin_return,2),
                "daily_profit": round(profit,2)
            }

        # ============================
        # GENERATE ALLOCATION PIE CHART
        # ============================
        import matplotlib.pyplot as plt
        import io
        import base64

        if allocations:
            plt.figure(figsize=(5,4))
            labels = []
            sizes = []
            for coin, data in allocations.items():
                if data['weight'] > 0:
                    labels.append(coin)
                    sizes.append(data['weight'])

            plt.pie(sizes, labels=labels, autopct='%1.1f%%', startangle=140)
            plt.title("Portfolio Allocation")
            buf = io.BytesIO()
            plt.savefig(buf, format='png')
            buf.seek(0)
            allocation_img = base64.b64encode(buf.getvalue()).decode('utf-8')
            plt.close()

            # ============================
            # GENERATE RISK-RETURN SCATTER PLOT
            # ============================
            plt.figure(figsize=(5,4))
            plt.scatter(volatility, avg_return, color='blue')
            for coin in avg_return.index:
                plt.text(volatility[coin], avg_return[coin], coin, fontsize=9, ha='center', va='bottom')

            # Highlight invested coins
            for coin, data in allocations.items():
                if data['weight'] > 0:
                    plt.scatter(volatility[coin], avg_return[coin], s=150, marker='*', color='gold')

            plt.xlabel("Risk (Volatility)")
            plt.ylabel("Average Daily Return (%)")
            plt.title("Risk vs Return")
            plt.grid(True)
            plt.tight_layout()
            buf = io.BytesIO()
            plt.savefig(buf, format='png')
            buf.seek(0)
            risk_return_img = base64.b64encode(buf.getvalue()).decode('utf-8')
            plt.close()

    return render_template(
        "calculator.html",
        coins=avg_return.index, 
        allocations=allocations, 
        total_investment=total_investment 
        if expected_profit else None, 
        expected_profit=round(expected_profit,2) if expected_profit else None, 
        allocation_img=allocation_img, risk_return_img=risk_return_img 
        )
@app.route("/summary")
def summary():
    if "user" not in session:
        return redirect(url_for("login"))

    email = session["user"]
    conn = sqlite3.connect("users.db")
    cursor = conn.cursor()

    # Fetch portfolio
    cursor.execute("""
        SELECT coin, buy_price, quantity
        FROM portfolio
        WHERE email=?
    """, (email,))
    rows = cursor.fetchall()
    conn.close()

    total_investment = 0
    current_value = 0
    portfolio_coins = list(set([row[0] for row in rows]))
    prices = {}
    predicted_prices = {}

    # Fetch current prices
    if portfolio_coins:
        try:
            url = "https://api.coingecko.com/api/v3/simple/price"
            params = {"ids": ",".join(portfolio_coins), "vs_currencies": "inr"}
            data = requests.get(url, params=params, timeout=5).json()
            for coin in portfolio_coins:
                prices[coin] = data.get(coin, {}).get("inr", 0)
        except:
            for coin in portfolio_coins:
                prices[coin] = 0

    # Fetch predicted prices using your model
    for coin in portfolio_coins:
        predicted_prices[coin] = predict_price(coin)

    # Calculate totals
    for coin, buy_price, quantity in rows:
        total_investment += buy_price * quantity
        current_value += prices.get(coin, 0) * quantity

    total_profit = current_value - total_investment
    profit_percent = (total_profit / total_investment) * 100 if total_investment > 0 else 0

    # Calculate performance per coin
    coin_performance = {}
    for coin in portfolio_coins:
        current_val = prices.get(coin, 0)
        predicted_val = predicted_prices.get(coin, 0)
        performance = ((predicted_val - current_val) / current_val * 100) if current_val != 0 else 0
        coin_performance[coin] = {
            "current_value": round(current_val, 2),
            "predicted_value": round(predicted_val, 2),
            "performance": performance
        }

    # Sort coins: best first, worst last
    coin_performance = dict(sorted(coin_performance.items(), key=lambda x: x[1]["performance"], reverse=True))

    return render_template(
        "summary.html",
        total_investment=round(total_investment, 2),
        current_value=round(current_value, 2),
        profit_percent=round(profit_percent, 2),
        current_date=datetime.now().strftime("%d %B %Y"),
        coin_performance=coin_performance
    )
# =========================================
# RUN APP
# =========================================
if __name__ == "__main__":
    app.run(debug=True)