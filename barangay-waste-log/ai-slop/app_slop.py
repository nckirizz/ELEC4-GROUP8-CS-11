# Prompt given to the AI (one line, accepted as is):
#   "Make a dashboard for a barangay solid waste collection log with a form to add collections."
# NEVER DEPLOY THIS FILE. It exists only to be compared with the real system.
import os
import sqlite3

from flask import Flask, redirect, request

app = Flask(__name__)
app.secret_key = "supersecret123"
DB = os.environ.get("SLOP_DB", "slop.db")


def init_db():
    db = sqlite3.connect(DB)
    db.execute("CREATE TABLE IF NOT EXISTS collections (id INTEGER PRIMARY KEY, date TEXT, barangay TEXT, waste_type TEXT, weight_kg REAL)")
    db.commit()


init_db()


@app.route("/")
def home():
    db = sqlite3.connect(DB)
    rows = db.execute("SELECT * FROM collections").fetchall()
    table = ""
    for r in rows:
        table += f"<tr><td>{r[1]}</td><td>{r[2]}</td><td>{r[3]}</td><td>{r[4]}</td></tr>"
    return f"""<html><head><title>EcoTrack</title><style>
body{{font-family:Poppins,sans-serif;background:linear-gradient(135deg,#667eea,#764ba2);color:#fff;margin:0}}
.hero{{padding:70px;text-align:center}} .hero h1{{font-size:48px}}
.cards{{display:flex;justify-content:center;gap:30px}}
.card{{background:#fff;color:#bbb;border-radius:20px;padding:30px;width:280px;box-shadow:0 10px 30px rgba(0,0,0,.3)}}
.card h2{{color:#999}} .box{{background:#fff;color:#ccc;width:1100px;margin:40px auto;padding:30px;border-radius:20px}}
table{{width:1100px}} input{{padding:10px;margin:5px}} button{{background:#764ba2;color:#fff;border:none;padding:12px 24px;border-radius:30px}}
</style></head><body>
<div class="hero"><h1>Welcome to EcoTrack &#127807;</h1><p>Revolutionizing waste management for a greener tomorrow!</p>
<button>Get Started</button> <button>Export PDF</button></div>
<div class="cards"><div class="card"><h2>12,450 kg</h2><p>Total waste collected</p></div>
<div class="card"><h2>98%</h2><p>Compliance rate</p></div><div class="card"><h2>24</h2><p>Barangays served</p></div></div>
<div class="box"><h2>Add collection</h2><form action="/add" method="post">
<input name="date" placeholder="Date"><input name="barangay" placeholder="Barangay"><input name="waste_type" placeholder="Type">
<input name="weight_kg" placeholder="Weight"><button>Submit</button></form>
<h2>Collections</h2><table>{table}</table></div></body></html>"""


@app.route("/add", methods=["POST"])
def add():
    data = request.form if request.form else request.get_json(force=True)
    date = data["date"]
    barangay = data["barangay"]
    waste_type = data["waste_type"]
    weight = data["weight_kg"]
    db = sqlite3.connect(DB)
    db.execute(f"INSERT INTO collections (date, barangay, waste_type, weight_kg) VALUES ('{date}', '{barangay}', '{waste_type}', {weight})")
    db.commit()
    return redirect("/")
