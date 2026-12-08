import json
from datetime import date

import pandas as pd
import streamlit as st
import firebase_admin
from firebase_admin import credentials, firestore

st.set_page_config(page_title="Budget and loan", page_icon=":material/savings:", layout="wide")

# ---------- Login ----------
if not st.user.is_logged_in:
    st.title("Budget and loan")
    st.button("Log in with Google", on_click=st.login, type="primary")
    st.stop()

email = (st.user.email or "").lower()
allowed = [e.lower() for e in st.secrets.get("allowed_emails", [])]
if allowed and email not in allowed:
    st.error("This Google account doesn't have access.")
    st.button("Log out", on_click=st.logout)
    st.stop()

# ---------- Firestore ----------
@st.cache_resource
def get_db():
    if not firebase_admin._apps:
        firebase_admin.initialize_app(credentials.Certificate(dict(st.secrets["firebase"])))
    return firestore.client()

doc_ref = get_db().collection("budgets").document(email)

# ---------- Helpers ----------
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
DEFAULT_BUCKETS = [
    ("Rent incl. heating", 550), ("Electricity", 45), ("Internet and mobile", 40),
    ("Rundfunkbeitrag", 18.36), ("Groceries and household", 300), ("Deutschlandticket", 66.8),
    ("Insurance", 15), ("Eating out and leisure", 150), ("Clothes and personal care", 60),
    ("Subscriptions", 20),
]

def key_of(y, m): return f"{y}-{m:02d}"
def next_key(k):
    y, m = map(int, k.split("-")); m += 1
    if m > 12: y, m = y + 1, 1
    return key_of(y, m)
def label(k):
    y, m = map(int, k.split("-")); return f"{MONTHS[m - 1]} {y}"
def eur(x): return f"€{x:,.0f}".replace(",", ".")
def inr(x):
    n = int(round(x)); s = str(abs(n))
    if len(s) > 3:
        head, tail, parts = s[:-3], s[-3:], []
        while len(head) > 2:
            parts.insert(0, head[-2:]); head = head[:-2]
        if head: parts.insert(0, head)
        s = ",".join(parts) + "," + tail
    return ("-" if n < 0 else "") + "₹" + s
def val(x): return float(x) if x is not None else 0.0

def new_month(prev=None):
    return {
        "salary": prev["salary"] if prev else 3000.0,
        "account": None,
        "buckets": [dict(b) for b in prev["buckets"]] if prev else [{"name": n, "amount": a} for n, a in DEFAULT_BUCKETS],
        "emergency": prev["emergency"] if prev else 300.0,
        "extras": [], "loanEur": None, "loanInr": None,
    }

def default_state():
    k = key_of(date.today().year, date.today().month)
    return {"settings": {"balance": 1143173.0, "rate": 12.3, "fx": 105.0, "plannedEur": 1335.0, "startMonth": "2027-01"},
            "months": {k: new_month()}, "current": k}

def load():
    snap = doc_ref.get()
    return snap.to_dict()["data"] if snap.exists else default_state()

def persist():
    now = json.dumps(S, sort_keys=True)
    if now != st.session_state.saved:
        try:
            doc_ref.set({"data": S, "updated_at": firestore.SERVER_TIMESTAMP})
            st.session_state.saved = now
        except Exception as e:
            st.sidebar.error(f"Couldn't save: {e}")

st.session_state.setdefault("gen", 0)
if "data" not in st.session_state:
    st.session_state.data = load()
    st.session_state.saved = json.dumps(st.session_state.data, sort_keys=True)
S = st.session_state.data
gen = st.session_state.gen

# ---------- Sidebar ----------
with st.sidebar:
    st.caption(f"Signed in as {email}")
    keys = sorted(S["months"], reverse=True)
    if S["current"] not in keys: S["current"] = keys[0]
    cur = st.selectbox("Month", keys, index=keys.index(S["current"]), format_func=label, key=f"month_{gen}")
    S["current"] = cur

    if st.button("New month"):
        last = sorted(S["months"])[-1]; k = next_key(last)
        S["months"][k] = new_month(S["months"][last]); S["current"] = k
        st.session_state.gen += 1; persist(); st.rerun()
    if st.button("Reload from cloud"):
        del st.session_state["data"]; st.session_state.gen += 1; st.rerun()

    with st.expander("Loan settings"):
        cfg = S["settings"]
        cfg["balance"] = st.number_input("Loan balance at start (₹)", min_value=0.0, value=float(cfg["balance"]), step=1000.0, key=f"bal_{gen}")
        cfg["rate"] = st.number_input("Interest rate (%)", min_value=0.0, value=float(cfg["rate"]), step=0.05, key=f"rate_{gen}")
        cfg["fx"] = st.number_input("Exchange rate (₹ per €)", min_value=1.0, value=float(cfg["fx"]), step=0.5, key=f"fx_{gen}")
        cfg["plannedEur"] = st.number_input("Planned loan payment (€ per month)", min_value=0.0, value=float(cfg["plannedEur"]), step=50.0, key=f"plan_{gen}")
        start = st.text_input("Balance applies from (YYYY-MM)", value=cfg["startMonth"], key=f"start_{gen}")
        try:
            y, m_ = map(int, start.split("-"))
            if 1 <= m_ <= 12: cfg["startMonth"] = key_of(y, m_)
            else: raise ValueError
        except ValueError:
            st.caption(":red[Use the format 2027-01]")
    st.button("Log out", on_click=st.logout)

# ---------- Current month ----------
m = S["months"][cur]
fx = S["settings"]["fx"]
wk = lambda name: f"{name}_{cur}_{gen}"

st.title(f"Budget · {label(cur)}")
top = st.container()

left, right = st.columns(2)
with left:
    st.subheader("Salary, savings and loan (€)")
    m["salary"] = st.number_input("Net salary", min_value=0.0, value=val(m["salary"]), step=50.0, key=wk("salary"))
    m["account"] = st.number_input("Total in account after salary", value=m["account"], step=50.0,
                                   placeholder="Enter right after payday", key=wk("account"))
    m["emergency"] = st.number_input("Put in emergency fund", min_value=0.0, value=val(m["emergency"]), step=50.0, key=wk("emergency"))
    m["loanEur"] = st.number_input("Paid towards loan (€)", min_value=0.0, value=m["loanEur"], step=50.0,
                                   placeholder="0", key=wk("loanEur"))
    m["loanInr"] = st.number_input("Credited to loan (₹)", min_value=0.0, value=m["loanInr"], step=100.0,
                                   placeholder=f"{round(val(m['loanEur']) * fx)} from €",
                                   help="Leave empty to use € × exchange rate. Include the ₹4,083 auto-debit.",
                                   key=wk("loanInr"))

def editor(name, rows, text_col, text_label):
    base = f"base_{name}_{cur}_{gen}"
    if base not in st.session_state:
        df = pd.DataFrame(rows, columns=[text_col, "amount"])
        df[text_col] = df[text_col].astype("string")
        df["amount"] = pd.to_numeric(df["amount"], errors="coerce").astype("float")
        st.session_state[base] = df
    out_df = st.data_editor(
        st.session_state[base], num_rows="dynamic", hide_index=True, use_container_width=True, key=f"ed_{name}_{cur}_{gen}",
        column_config={
            text_col: st.column_config.TextColumn(text_label),
            "amount": st.column_config.NumberColumn("Amount (€)", min_value=0.0, step=0.01, format="€%.2f"),
        })
    result = []
    for _, r in out_df.iterrows():
        t, a = r[text_col], r["amount"]
        if (pd.isna(t) or not str(t).strip()) and pd.isna(a): continue
        result.append({text_col: "" if pd.isna(t) else str(t), "amount": None if pd.isna(a) else float(a)})
    return result

with right:
    st.subheader("Monthly buckets")
    m["buckets"] = editor("buckets", m["buckets"], "name", "Bucket")

st.subheader("Additional costs")
m["extras"] = editor("extras", m["extras"], "desc", "What was it?")

# ---------- Calculations ----------
b_tot = sum(val(b["amount"]) for b in m["buckets"])
x_tot = sum(val(x["amount"]) for x in m["extras"])
going_out = b_tot + x_tot + val(m["emergency"]) + val(m["loanEur"])
projected = val(m["account"]) - going_out

def schedule():
    c = S["settings"]; r = c["rate"] / 1200; P = float(c["balance"]); k = c["startMonth"]
    rows, never = [], False
    for _ in range(600):
        if P <= 0.5: break
        rec = S["months"].get(k)
        if rec:
            pay = rec["loanInr"] if rec.get("loanInr") is not None else val(rec.get("loanEur")) * c["fx"]
        else:
            pay = val(c["plannedEur"]) * c["fx"]
        interest = P * r
        if not rec and pay <= interest:
            never = True; break
        paid = min(pay, P + interest); P = P + interest - paid
        rows.append({"key": k, "Month": label(k), "Paid": paid, "Interest": interest, "Balance": P,
                     "Type": "Paid" if rec else "Planned"})
        k = next_key(k)
    return rows, never or P > 0.5, P

rows, never, left_over = schedule()
after = next((r["Balance"] for r in rows if r["key"] == cur), None)
total_interest = sum(r["Interest"] for r in rows)

with top:
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Projected before next salary", eur(projected) if m["account"] is not None else "Enter account total")
    c2.metric("Going out this month", eur(going_out))
    if cur < S["settings"]["startMonth"]:
        c3.metric("Loan balance after this month", "Not started")
    else:
        c3.metric("Loan balance after this month", inr(after) if after is not None else ("–" if never else inr(0)))
    c4.metric("Loan paid off", "Not on this plan" if never else (rows[-1]["Month"] if rows else "Paid off"))
    st.caption(f"Buckets {eur(b_tot)} · Additional {eur(x_tot)} · Emergency fund {eur(val(m['emergency']))} · "
               f"Loan {eur(val(m['loanEur']))} · Salary left after all of this: {eur(val(m['salary']) - going_out)}")
    if m["account"] is not None and projected < 0:
        st.warning("You'll run out of money before your next salary at this rate.")

# ---------- Loan schedule ----------
st.subheader("Loan schedule")
if rows:
    df = pd.DataFrame(rows)
    st.line_chart(df.set_index("key")["Balance"], height=220)
    show = df[["Month", "Paid", "Interest", "Balance", "Type"]].copy()
    for col in ["Paid", "Interest", "Balance"]:
        show[col] = show[col].map(inr)
    st.dataframe(show, hide_index=True, use_container_width=True, height=360)
if never:
    st.error(f"Your planned payment doesn't cover the monthly interest of about "
             f"{inr(left_over * S['settings']['rate'] / 1200)}. Raise it in loan settings.")
else:
    st.caption(f"Total interest from {label(S['settings']['startMonth'])}: about {inr(total_interest)}. "
               "Recorded months use what you paid; later months use your planned payment. "
               "Estimated with monthly interest, so it will differ slightly from Credila's daily calculation.")

persist()