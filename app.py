import streamlit as st
import sqlite3, hashlib, secrets, os, uuid, json
from datetime import date, datetime, timedelta
from pathlib import Path
import pandas as pd
import plotly.express as px

APP_DIR = Path(__file__).parent
DB_PATH = APP_DIR / "garden.db"
UPLOAD_DIR = APP_DIR / "uploads"
for folder in ["plants", "locations", "receipts", "growth"]:
    (UPLOAD_DIR / folder).mkdir(parents=True, exist_ok=True)

st.set_page_config(page_title="Seminary Garden Manager", page_icon="🌿", layout="wide")
st.markdown("""
<style>
.stApp {background:#f5f8f3}
[data-testid="stSidebar"] {background:#eaf1e6}
.metric-card {background:white;padding:18px;border-radius:14px;border:1px solid #e1eadc}
h1,h2,h3 {color:#244b32}
</style>
""", unsafe_allow_html=True)

ROLES = ["Admin", "Garden Manager", "Viewer"]
PERMISSIONS = {
    "Admin": {"read", "write", "delete", "users", "settings"},
    "Garden Manager": {"read", "write"},
    "Viewer": {"read"}
}
CATEGORIES = ["Medicinal Plants","Aromatic Plants","Herbal Plants","Flowering Plants","Trees","Shrubs","Climbers","Indoor Plants","Outdoor Plants","Vegetable Plants","Other Plants"]
TASK_CATEGORIES = ["Watering","Pruning","Fertilizing","Weeding","Soil preparation","Pest inspection","Planting","Cleaning","Compost preparation","Other activities"]
EXPENSE_CATEGORIES = ["Seeds","Saplings","Fertilizers","Soil","Gardening tools","Water","Maintenance","Other expenses"]

def conn():
    c = sqlite3.connect(DB_PATH, check_same_thread=False)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    return c

def init_db():
    c=conn()
    c.executescript("""
    CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, full_name TEXT, email TEXT, salt TEXT NOT NULL, password_hash TEXT NOT NULL, role TEXT NOT NULL, active INTEGER DEFAULT 1, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS categories(id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL);
    CREATE TABLE IF NOT EXISTS families(id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL);
    CREATE TABLE IF NOT EXISTS locations(id INTEGER PRIMARY KEY, location_code TEXT UNIQUE, name TEXT NOT NULL, description TEXT, photo TEXT, available_space TEXT, notes TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS plants(id INTEGER PRIMARY KEY, plant_code TEXT UNIQUE, tamil_name TEXT, english_name TEXT, common_name TEXT, scientific_name TEXT, family TEXT, category TEXT, description TEXT, traditional_uses TEXT, medicinal_uses TEXT, date_planted TEXT, quantity INTEGER DEFAULT 1, location_id INTEGER, soil_type TEXT, water_requirements TEXT, sunlight_requirements TEXT, growth_status TEXT, height REAL, notes TEXT, created_by INTEGER, created_at TEXT DEFAULT CURRENT_TIMESTAMP, FOREIGN KEY(location_id) REFERENCES locations(id) ON DELETE SET NULL, FOREIGN KEY(created_by) REFERENCES users(id));
    CREATE TABLE IF NOT EXISTS plant_photos(id INTEGER PRIMARY KEY, plant_id INTEGER, path TEXT, uploaded_at TEXT DEFAULT CURRENT_TIMESTAMP, FOREIGN KEY(plant_id) REFERENCES plants(id) ON DELETE CASCADE);
    CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY, title TEXT, description TEXT, category TEXT, plant_id INTEGER, location_id INTEGER, assigned_to INTEGER, start_date TEXT, due_date TEXT, priority TEXT, status TEXT DEFAULT 'Pending', completion_date TEXT, notes TEXT, created_by INTEGER, created_at TEXT DEFAULT CURRENT_TIMESTAMP, FOREIGN KEY(plant_id) REFERENCES plants(id) ON DELETE SET NULL, FOREIGN KEY(location_id) REFERENCES locations(id) ON DELETE SET NULL, FOREIGN KEY(assigned_to) REFERENCES users(id));
    CREATE TABLE IF NOT EXISTS watering(id INTEGER PRIMARY KEY, plant_id INTEGER, watered_on TEXT, frequency_days INTEGER, next_due TEXT, status TEXT, notes TEXT, recorded_by INTEGER, FOREIGN KEY(plant_id) REFERENCES plants(id) ON DELETE CASCADE, FOREIGN KEY(recorded_by) REFERENCES users(id));
    CREATE TABLE IF NOT EXISTS growth(id INTEGER PRIMARY KEY, plant_id INTEGER, observed_on TEXT, height REAL, leaves INTEGER, condition TEXT, health TEXT, photo TEXT, notes TEXT, recorded_by INTEGER, FOREIGN KEY(plant_id) REFERENCES plants(id) ON DELETE CASCADE, FOREIGN KEY(recorded_by) REFERENCES users(id));
    CREATE TABLE IF NOT EXISTS expenses(id INTEGER PRIMARY KEY, expense_code TEXT UNIQUE, title TEXT, category TEXT, amount REAL, spent_on TEXT, description TEXT, plant_id INTEGER, location_id INTEGER, receipt TEXT, entered_by INTEGER, created_at TEXT DEFAULT CURRENT_TIMESTAMP, FOREIGN KEY(plant_id) REFERENCES plants(id) ON DELETE SET NULL, FOREIGN KEY(location_id) REFERENCES locations(id) ON DELETE SET NULL, FOREIGN KEY(entered_by) REFERENCES users(id));
    CREATE TABLE IF NOT EXISTS audit_log(id INTEGER PRIMARY KEY, user_id INTEGER, action TEXT, entity TEXT, entity_id INTEGER, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
    """)
    for x in CATEGORIES: c.execute("INSERT OR IGNORE INTO categories(name) VALUES(?)",(x,))
    # First-run credentials are intentionally seeded only when no users exist.
    if c.execute("SELECT COUNT(*) n FROM users").fetchone()["n"] == 0:
        salt=secrets.token_hex(16)
        ph=hashlib.pbkdf2_hmac("sha256","ChangeMe123!".encode(),salt.encode(),260000).hex()
        c.execute("INSERT INTO users(username,full_name,email,salt,password_hash,role) VALUES(?,?,?,?,?,?)",("admin","System Administrator","",salt,ph,"Admin"))
    c.commit(); c.close()

def pw_hash(password, salt):
    return hashlib.pbkdf2_hmac("sha256",password.encode(),salt.encode(),260000).hex()

def log_action(user, action, entity, entity_id=None):
    c=conn(); c.execute("INSERT INTO audit_log(user_id,action,entity,entity_id) VALUES(?,?,?,?)",(user["id"],action,entity,entity_id)); c.commit(); c.close()

def allowed(permission):
    return permission in PERMISSIONS.get(st.session_state.get("role",""), set())

def require(permission):
    if not allowed(permission):
        st.error("You do not have permission to perform this action.")
        st.stop()

def qdf(sql, params=()):
    c=conn(); d=pd.read_sql_query(sql,c,params=params); c.close(); return d

def options(table, label_col="name"):
    d=qdf(f"SELECT id,{label_col} FROM {table} ORDER BY {label_col}")
    return {str(r[label_col]):int(r["id"]) for _,r in d.iterrows()}

def save_upload(file, folder):
    if not file: return None
    ext=Path(file.name).suffix.lower()
    if ext not in [".jpg",".jpeg",".png",".webp"]: raise ValueError("Only JPG, PNG and WEBP images are allowed.")
    name=f"{uuid.uuid4().hex}{ext}"
    dest=UPLOAD_DIR/folder/name
    dest.write_bytes(file.getbuffer())
    return str(dest.relative_to(APP_DIR))

def img(path, width=240):
    if path and (APP_DIR/path).exists(): st.image(str(APP_DIR/path), width=width)

def login_screen():
    left, center, right = st.columns([1, 1.2, 1])
    with center:
        st.image(str(APP_DIR / "green_sams_logo.jpg"), use_container_width=True)
    st.markdown("<h1 style='text-align:center'>GREEN SAMS</h1><p style='text-align:center'>Seminary Garden Management System</p>",unsafe_allow_html=True)
    with st.form("login"):
        u=st.text_input("Username")
        p=st.text_input("Password",type="password")
        go=st.form_submit_button("Sign in",use_container_width=True)
    if go:
        c=conn(); user=c.execute("SELECT * FROM users WHERE username=? AND active=1",(u.strip(),)).fetchone(); c.close()
        if user and secrets.compare_digest(pw_hash(p,user["salt"]),user["password_hash"]):
            st.session_state.update(auth=True,user_id=user["id"],username=user["username"],full_name=user["full_name"],role=user["role"])
            st.rerun()
        st.error("Invalid username or password.")
    st.info("First login: username `admin` • password `ChangeMe123!` — change it immediately in Profile.")

init_db()
if not st.session_state.get("auth"):
    login_screen(); st.stop()

user={"id":st.session_state.user_id,"username":st.session_state.username,"full_name":st.session_state.full_name,"role":st.session_state.role}
with st.sidebar:
    st.image(str(APP_DIR / "green_sams_logo.jpg"), use_container_width=True)
    st.markdown("## GREEN SAMS")
    st.caption(f"Garden Management System · {user['full_name']} · {user['role']}")
    page=st.radio("Navigation",["Dashboard","Plants","Garden Locations","Tasks","Watering","Growth Monitoring","Expenses","Reports","Profile"] + (["User Management","Settings"] if user["role"]=="Admin" else []))
    if st.button("Log out",use_container_width=True):
        for k in ["auth","user_id","username","full_name","role"]: st.session_state.pop(k,None)
        st.rerun()

def plant_options():
    d=qdf("SELECT id,plant_code,COALESCE(scientific_name,english_name,common_name,'Plant') label FROM plants ORDER BY label")
    return {f"{r['plant_code']} — {r['label']}":int(r["id"]) for _,r in d.iterrows()}
def loc_options():
    return options("locations")

def dashboard():
    st.title("🌿 Garden Dashboard")
    p=qdf("SELECT * FROM plants"); l=qdf("SELECT * FROM locations"); t=qdf("SELECT * FROM tasks"); e=qdf("SELECT * FROM expenses")
    fam=p["family"].nunique() if not p.empty else 0
    healthy=int((p["growth_status"].fillna("").str.lower().isin(["healthy","good"])).sum()) if not p.empty else 0
    attention=len(p)-healthy
    pending=int(t["status"].isin(["Pending","In Progress"]).sum()) if not t.empty else 0
    completed=int((t["status"]=="Completed").sum()) if not t.empty else 0
    spend=float(e["amount"].sum()) if not e.empty else 0
    vals=[("Total plants",int(p["quantity"].sum()) if not p.empty else 0),("Plant species",len(p)),("Garden locations",len(l)),("Plant families",fam),("Healthy plant records",healthy),("Need attention",attention),("Pending tasks",pending),("Completed tasks",completed),("Total expenditure",f"₹{spend:,.2f}")]
    cols=st.columns(3)
    for i,(label,val) in enumerate(vals):
        with cols[i%3]: st.metric(label,val)
    a,b=st.columns(2)
    with a:
        st.subheader("Plant categories")
        if not p.empty: st.plotly_chart(px.pie(p,names="category",values="quantity",hole=.45),use_container_width=True)
        else: st.info("No plant records yet.")
    with b:
        st.subheader("Monthly expenditure")
        if not e.empty:
            e["month"]=pd.to_datetime(e["spent_on"],errors="coerce").dt.to_period("M").astype(str)
            m=e.groupby("month",as_index=False)["amount"].sum()
            st.plotly_chart(px.bar(m,x="month",y="amount",labels={"amount":"INR"}),use_container_width=True)
        else: st.info("No expense records yet.")
    c1,c2=st.columns(2)
    with c1:
        st.subheader("Recent plant registrations")
        st.dataframe(p.sort_values("created_at",ascending=False).head(6)[["plant_code","tamil_name","english_name","scientific_name","created_at"]] if not p.empty else p,use_container_width=True,hide_index=True)
        st.subheader("Upcoming tasks")
        if not t.empty:
            up=t[(t.status.isin(["Pending","In Progress"])) & (pd.to_datetime(t.due_date,errors="coerce")>=pd.Timestamp(date.today()))].sort_values("due_date").head(8)
            st.dataframe(up[["title","category","due_date","priority","status"]],use_container_width=True,hide_index=True)
        else: st.info("No tasks.")
    with c2:
        st.subheader("Recent garden activities")
        st.dataframe(t.sort_values("created_at",ascending=False).head(6)[["title","category","status","due_date"]] if not t.empty else t,use_container_width=True,hide_index=True)
        st.subheader("Upcoming / overdue watering")
        w=qdf("SELECT w.*,p.plant_code,p.english_name FROM watering w JOIN plants p ON p.id=w.plant_id ORDER BY w.next_due")
        if not w.empty: st.dataframe(w[["plant_code","english_name","watered_on","next_due","status"]].head(8),use_container_width=True,hide_index=True)
        else: st.info("No watering records.")

def plants_page():
    st.title("🌿 Plant Management")
    d=qdf("SELECT p.*,l.name location FROM plants p LEFT JOIN locations l ON l.id=p.location_id ORDER BY p.scientific_name")
    with st.expander("Search and filter",expanded=True):
        term=st.text_input("Search by name, Plant ID or scientific name")
        families=["All"]+sorted(d.family.dropna().unique().tolist()) if not d.empty else ["All"]
        cats=["All"]+sorted(d.category.dropna().unique().tolist()) if not d.empty else ["All"]
        locs=["All"]+sorted(d.location.dropna().unique().tolist()) if not d.empty else ["All"]
        x,y,z=st.columns(3)
        f=x.selectbox("Family",families); cat=y.selectbox("Category",cats); loc=z.selectbox("Location",locs)
    if not d.empty:
        if term: d=d[d.astype(str).apply(lambda col: col.str.contains(term,case=False,na=False)).any(axis=1)]
        if f!="All": d=d[d.family==f]
        if cat!="All": d=d[d.category==cat]
        if loc!="All": d=d[d.location==loc]
    if allowed("write"):
        with st.expander("➕ Register a new plant"):
            with st.form("newplant",clear_on_submit=True):
                c1,c2,c3=st.columns(3)
                tamil=c1.text_input("Tamil name"); english=c2.text_input("English name"); common=c3.text_input("Common name")
                scientific=c1.text_input("Scientific name"); family=c2.text_input("Botanical family"); category=c3.selectbox("Category",CATEGORIES)
                desc=st.text_area("Plant description"); trad=st.text_area("Traditional uses"); med=st.text_area("Medicinal uses")
                c1,c2,c3=st.columns(3)
                planted=c1.date_input("Date planted",value=date.today()); qty=c2.number_input("Number of plants",1,100000,1); locmap=loc_options()
                locname=c3.selectbox("Garden location",["—"]+list(locmap))
                soil=c1.text_input("Soil type"); water=c2.text_input("Water requirements"); sun=c3.text_input("Sunlight requirements")
                status=c1.selectbox("Growth status",["Healthy","Needs attention","Dormant","Newly planted"]); height=c2.number_input("Plant height (cm)",0.0,100000.0,0.0); notes=c3.text_input("Additional notes")
                photos=st.file_uploader("Plant photographs (multiple)",type=["jpg","jpeg","png","webp"],accept_multiple_files=True)
                submit=st.form_submit_button("Save plant",type="primary")
            if submit:
                if not (english or common or scientific): st.error("Enter at least an English, common or scientific name.")
                else:
                    c=conn(); code="PL-"+uuid.uuid4().hex[:8].upper()
                    cur=c.execute("""INSERT INTO plants(plant_code,tamil_name,english_name,common_name,scientific_name,family,category,description,traditional_uses,medicinal_uses,date_planted,quantity,location_id,soil_type,water_requirements,sunlight_requirements,growth_status,height,notes,created_by) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (code,tamil,english,common,scientific,family,category,desc,trad,med,str(planted),qty,locmap.get(locname),soil,water,sun,status,height,notes,user["id"]))
                    pid=cur.lastrowid
                    for ph in photos or []:
                        path=save_upload(ph,"plants"); c.execute("INSERT INTO plant_photos(plant_id,path) VALUES(?,?)",(pid,path))
                    c.commit(); c.close(); log_action(user,"CREATE","plant",pid); st.success(f"Plant saved. Plant ID: {code}"); st.rerun()
    if d.empty: st.info("No plants registered. Use the form above to add the first plant.")
    else:
        for _,r in d.iterrows():
            with st.container(border=True):
                a,b=st.columns([1,4])
                photos=qdf("SELECT path FROM plant_photos WHERE plant_id=?",(int(r.id),))
                with a:
                    if not photos.empty: img(photos.iloc[0]["path"],150)
                    else: st.markdown("🌱")
                with b:
                    st.subheader(f"{r.tamil_name or ''}  {r.english_name or r.common_name or 'Unnamed plant'}")
                    st.caption(f"{r.plant_code} · {r.scientific_name or 'Scientific name not entered'} · {r.family or 'Family not entered'}")
                    st.write(f"Category: {r.category or '—'} | Location: {r.location or '—'} | Quantity: {r.quantity} | Status: {r.growth_status or '—'}")
                    with st.expander("Complete plant profile"):
                        tabs=st.tabs(["Overview","Classification & uses","Photographs","Growth history","Care & watering","Related tasks","Edit / delete"])
                        with tabs[0]:
                            st.write(r.description or "No description."); st.write("Planted:",r.date_planted," | Height:",r.height,"cm"); st.write(r.notes or "")
                        with tabs[1]:
                            st.write({"Scientific name":r.scientific_name,"Family":r.family,"Category":r.category,"Traditional uses":r.traditional_uses,"Medicinal uses":r.medicinal_uses})
                        with tabs[2]:
                            for _,ph in photos.iterrows(): img(ph.path,220)
                            if allowed("write"):
                                newphotos=st.file_uploader("Add photographs",type=["jpg","jpeg","png","webp"],accept_multiple_files=True,key=f"ph{r.id}")
                                if st.button("Upload photographs",key=f"up{r.id}"):
                                    c=conn()
                                    for ph in newphotos or []: c.execute("INSERT INTO plant_photos(plant_id,path) VALUES(?,?)",(int(r.id),save_upload(ph,"plants")))
                                    c.commit(); c.close(); st.rerun()
                        with tabs[3]:
                            g=qdf("SELECT * FROM growth WHERE plant_id=? ORDER BY observed_on DESC",(int(r.id),))
                            st.dataframe(g,use_container_width=True,hide_index=True)
                            if not g.empty: st.plotly_chart(px.line(g.sort_values("observed_on"),x="observed_on",y="height",markers=True),use_container_width=True)
                        with tabs[4]:
                            st.write({"Soil":r.soil_type,"Water":r.water_requirements,"Sunlight":r.sunlight_requirements})
                            w=qdf("SELECT * FROM watering WHERE plant_id=? ORDER BY watered_on DESC",(int(r.id),)); st.dataframe(w,use_container_width=True,hide_index=True)
                        with tabs[5]:
                            tt=qdf("SELECT title,category,due_date,status,priority FROM tasks WHERE plant_id=? ORDER BY due_date DESC",(int(r.id),)); st.dataframe(tt,use_container_width=True,hide_index=True)
                        with tabs[6]:
                            if allowed("write"):
                                with st.form(f"edit{r.id}"):
                                    en=st.text_input("English name",r.english_name or ""); sn=st.text_input("Scientific name",r.scientific_name or "")
                                    fam=st.text_input("Family",r.family or ""); stt=st.selectbox("Growth status",["Healthy","Needs attention","Dormant","Newly planted"],index=["Healthy","Needs attention","Dormant","Newly planted"].index(r.growth_status) if r.growth_status in ["Healthy","Needs attention","Dormant","Newly planted"] else 0)
                                    h=st.number_input("Height (cm)",0.0,100000.0,float(r.height or 0))
                                    if st.form_submit_button("Update plant"):
                                        c=conn(); c.execute("UPDATE plants SET english_name=?,scientific_name=?,family=?,growth_status=?,height=? WHERE id=?",(en,sn,fam,stt,h,int(r.id))); c.commit(); c.close(); log_action(user,"UPDATE","plant",int(r.id)); st.rerun()
                            if allowed("delete") and st.button("Delete plant",key=f"del{r.id}"):
                                st.session_state[f"confirm{r.id}"]=True
                            if st.session_state.get(f"confirm{r.id}"):
                                st.warning("Confirm permanent deletion?")
                                x,y=st.columns(2)
                                if x.button("Yes, delete",key=f"yes{r.id}"):
                                    c=conn(); c.execute("DELETE FROM plants WHERE id=?",(int(r.id),)); c.commit(); c.close(); log_action(user,"DELETE","plant",int(r.id)); st.rerun()
                                if y.button("Cancel",key=f"no{r.id}"): st.session_state[f"confirm{r.id}"]=False; st.rerun()

def locations_page():
    st.title("📍 Garden Locations")
    d=qdf("SELECT l.*,COUNT(p.id) plant_records,COALESCE(SUM(p.quantity),0) plant_count FROM locations l LEFT JOIN plants p ON p.location_id=l.id GROUP BY l.id ORDER BY l.name")
    if allowed("write"):
        with st.expander("Add garden location"):
            with st.form("locform"):
                name=st.text_input("Location name"); desc=st.text_area("Description"); space=st.text_input("Available space"); notes=st.text_input("Notes"); photo=st.file_uploader("Location photograph",type=["jpg","jpeg","png","webp"])
                if st.form_submit_button("Save location"):
                    if name.strip():
                        path=save_upload(photo,"locations") if photo else None
                        c=conn(); code="LOC-"+uuid.uuid4().hex[:7].upper(); c.execute("INSERT INTO locations(location_code,name,description,photo,available_space,notes) VALUES(?,?,?,?,?,?)",(code,name,desc,path,space,notes)); c.commit(); c.close(); st.rerun()
    if d.empty: st.info("No locations created yet.")
    for _,r in d.iterrows():
        with st.container(border=True):
            img(r.photo,180); st.subheader(f"{r.name} ({r.location_code})"); st.write(r.description or ""); st.write(f"Plant count: {r.plant_count} · Available space: {r.available_space or '—'}")
            pp=qdf("SELECT plant_code,english_name,scientific_name,quantity FROM plants WHERE location_id=?",(int(r.id),)); st.dataframe(pp,use_container_width=True,hide_index=True)
            if allowed("delete") and st.button("Delete location",key=f"dl{r.id}"):
                st.session_state[f"cl{r.id}"]=True
            if st.session_state.get(f"cl{r.id}"):
                st.warning("Plants will remain in the database but become unassigned.")
                if st.button("Confirm delete location",key=f"cdl{r.id}"):
                    c=conn(); c.execute("DELETE FROM locations WHERE id=?",(int(r.id),)); c.commit(); c.close(); st.rerun()

def tasks_page():
    st.title("🧤 Garden Tasks")
    if allowed("write"):
        with st.expander("Create task"):
            with st.form("taskform"):
                title=st.text_input("Task title"); cat=st.selectbox("Task category",TASK_CATEGORIES); desc=st.text_area("Description")
                po=plant_options(); lo=loc_options(); users=options("users","username")
                c1,c2,c3=st.columns(3); pn=c1.selectbox("Related plant",["—"]+list(po)); ln=c2.selectbox("Garden location",["—"]+list(lo)); ass=c3.selectbox("Assigned user",["—"]+list(users))
                c1,c2,c3=st.columns(3); start=c1.date_input("Start date"); due=c2.date_input("Due date",value=date.today()+timedelta(days=1)); priority=c3.selectbox("Priority",["Low","Medium","High","Urgent"]); notes=st.text_input("Notes")
                if st.form_submit_button("Create task"):
                    c=conn(); c.execute("INSERT INTO tasks(title,description,category,plant_id,location_id,assigned_to,start_date,due_date,priority,status,notes,created_by) VALUES(?,?,?,?,?,?,?,?,?,'Pending',?,?)",(title,desc,cat,po.get(pn),lo.get(ln),users.get(ass),str(start),str(due),priority,notes,user["id"])); c.commit(); c.close(); st.rerun()
    d=qdf("SELECT t.*,u.username assigned FROM tasks t LEFT JOIN users u ON u.id=t.assigned_to ORDER BY due_date")
    if d.empty: st.info("No tasks recorded.")
    for _,r in d.iterrows():
        with st.container(border=True):
            st.write(f"**{r.title}** · {r.category} · Due {r.due_date} · {r.priority} · Assigned: {r.assigned or '—'}")
            st.caption(f"{r.status} | {r.description or ''}")
            if allowed("write"):
                c1,c2=st.columns([2,1])
                new=c1.selectbox("Status",["Pending","In Progress","Completed","Cancelled"],index=["Pending","In Progress","Completed","Cancelled"].index(r.status),key=f"ts{r.id}")
                if c2.button("Save status",key=f"sv{r.id}"):
                    completed=str(date.today()) if new=="Completed" else None
                    c=conn(); c.execute("UPDATE tasks SET status=?,completion_date=? WHERE id=?",(new,completed,int(r.id))); c.commit(); c.close(); log_action(user,"UPDATE","task",int(r.id)); st.rerun()
                if allowed("delete") and st.button("Delete task",key=f"dt{r.id}"):
                    c=conn(); c.execute("DELETE FROM tasks WHERE id=?",(int(r.id),)); c.commit(); c.close(); st.rerun()

def watering_page():
    st.title("💧 Watering Tracker")
    po=plant_options()
    if allowed("write"):
        with st.form("waterform"):
            pn=st.selectbox("Plant",list(po) if po else ["No plants registered"]); day=st.date_input("Watering date",date.today()); freq=st.number_input("Watering frequency (days)",1,365,3); notes=st.text_input("Notes")
            if st.form_submit_button("Record watering"):
                if po:
                    c=conn(); c.execute("INSERT INTO watering(plant_id,watered_on,frequency_days,next_due,status,notes,recorded_by) VALUES(?,?,?,?,?,?,?)",(po[pn],str(day),freq,str(day+timedelta(days=freq)),"Scheduled",notes,user["id"])); c.commit(); c.close(); st.success("Watering record saved."); st.rerun()
    d=qdf("SELECT w.*,p.plant_code,p.english_name FROM watering w JOIN plants p ON p.id=w.plant_id ORDER BY next_due")
    if not d.empty:
        d["computed_status"]=d.next_due.apply(lambda x:"Overdue" if pd.to_datetime(x).date()<date.today() else "Upcoming")
        st.dataframe(d[["plant_code","english_name","watered_on","frequency_days","next_due","computed_status","notes"]],use_container_width=True,hide_index=True)
    else: st.info("No watering records.")

def growth_page():
    st.title("📈 Plant Growth Monitoring")
    po=plant_options()
    if allowed("write"):
        with st.form("growthform"):
            pn=st.selectbox("Plant",list(po) if po else ["No plants registered"]); obs=st.date_input("Observation date"); h=st.number_input("Height (cm)",0.0,100000.0,0.0); leaves=st.number_input("Number of leaves",0,1000000,0); cond=st.selectbox("Growth condition",["Excellent","Good","Moderate","Poor"]); health=st.selectbox("Health status",["Healthy","Needs attention","Diseased","Unknown"]); photo=st.file_uploader("Observation photograph",type=["jpg","jpeg","png","webp"]); notes=st.text_area("Observation notes")
            if st.form_submit_button("Save observation"):
                if po:
                    path=save_upload(photo,"growth") if photo else None
                    c=conn(); c.execute("INSERT INTO growth(plant_id,observed_on,height,leaves,condition,health,photo,notes,recorded_by) VALUES(?,?,?,?,?,?,?,?,?)",(po[pn],str(obs),h,leaves,cond,health,path,notes,user["id"])); c.commit(); c.close(); st.success("Growth observation saved."); st.rerun()
    d=qdf("SELECT g.*,p.plant_code,p.english_name FROM growth g JOIN plants p ON p.id=g.plant_id ORDER BY observed_on DESC")
    st.dataframe(d,use_container_width=True,hide_index=True)

def expenses_page():
    st.title("💰 Expense Management")
    po=plant_options(); lo=loc_options()
    if allowed("write"):
        with st.form("expenseform"):
            title=st.text_input("Expense title"); cat=st.selectbox("Category",EXPENSE_CATEGORIES); amount=st.number_input("Amount (INR)",0.0,100000000.0,0.0); spent=st.date_input("Date"); desc=st.text_area("Description")
            c1,c2=st.columns(2); pn=c1.selectbox("Related plant",["—"]+list(po)); ln=c2.selectbox("Related location",["—"]+list(lo)); receipt=st.file_uploader("Receipt photograph",type=["jpg","jpeg","png","webp"])
            if st.form_submit_button("Save expense"):
                path=save_upload(receipt,"receipts") if receipt else None
                c=conn(); code="EXP-"+uuid.uuid4().hex[:8].upper(); c.execute("INSERT INTO expenses(expense_code,title,category,amount,spent_on,description,plant_id,location_id,receipt,entered_by) VALUES(?,?,?,?,?,?,?,?,?,?)",(code,title,cat,amount,str(spent),desc,po.get(pn),lo.get(ln),path,user["id"])); c.commit(); c.close(); st.success("Expense saved."); st.rerun()
    d=qdf("SELECT e.*,u.username FROM expenses e LEFT JOIN users u ON u.id=e.entered_by ORDER BY spent_on DESC")
    st.metric("Total expenditure",f"₹{d.amount.sum():,.2f}" if not d.empty else "₹0.00")
    st.dataframe(d,use_container_width=True,hide_index=True)

def reports_page():
    st.title("📊 Reports")
    p=qdf("SELECT * FROM plants"); t=qdf("SELECT * FROM tasks"); e=qdf("SELECT * FROM expenses"); w=qdf("SELECT * FROM watering"); g=qdf("SELECT * FROM growth")
    st.subheader("Plant register"); st.dataframe(p,use_container_width=True,hide_index=True)
    st.subheader("Task report"); st.dataframe(t,use_container_width=True,hide_index=True)
    st.subheader("Expense report"); st.dataframe(e,use_container_width=True,hide_index=True)
    st.subheader("Watering and growth records")
    a,b=st.columns(2); a.dataframe(w,use_container_width=True,hide_index=True); b.dataframe(g,use_container_width=True,hide_index=True)
    for name,df in [("plant_register.csv",p),("tasks.csv",t),("expenses.csv",e),("watering.csv",w),("growth.csv",g)]:
        st.download_button(f"Download {name}",df.to_csv(index=False).encode("utf-8-sig"),file_name=name,mime="text/csv")

def profile_page():
    st.title("👤 Profile & Password")
    c=conn(); r=c.execute("SELECT * FROM users WHERE id=?",(user["id"],)).fetchone(); c.close()
    with st.form("profile"):
        full=st.text_input("Full name",r["full_name"] or ""); email=st.text_input("Email",r["email"] or "")
        old=st.text_input("Current password",type="password"); new=st.text_input("New password",type="password"); confirm=st.text_input("Confirm new password",type="password")
        if st.form_submit_button("Update profile"):
            c=conn(); c.execute("UPDATE users SET full_name=?,email=? WHERE id=?",(full,email,user["id"]))
            if new:
                if not secrets.compare_digest(pw_hash(old,r["salt"]),r["password_hash"]): st.error("Current password is incorrect."); c.rollback(); c.close(); st.stop()
                if len(new)<10 or new!=confirm: st.error("New password must be at least 10 characters and both entries must match."); c.rollback(); c.close(); st.stop()
                salt=secrets.token_hex(16); c.execute("UPDATE users SET salt=?,password_hash=? WHERE id=?",(salt,pw_hash(new,salt),user["id"]))
            c.commit(); c.close(); st.session_state.full_name=full; st.success("Profile updated."); st.rerun()

def users_page():
    require("users"); st.title("🔐 User Management")
    d=qdf("SELECT id,username,full_name,email,role,active,created_at FROM users ORDER BY username"); st.dataframe(d,use_container_width=True,hide_index=True)
    with st.expander("Create user"):
        with st.form("userform"):
            username=st.text_input("Username"); full=st.text_input("Full name"); email=st.text_input("Email"); role=st.selectbox("Role",ROLES); password=st.text_input("Temporary password",type="password")
            if st.form_submit_button("Create user"):
                if len(password)<10: st.error("Password must be at least 10 characters.")
                else:
                    salt=secrets.token_hex(16); c=conn()
                    try:
                        c.execute("INSERT INTO users(username,full_name,email,salt,password_hash,role) VALUES(?,?,?,?,?,?)",(username,full,email,salt,pw_hash(password,salt),role)); c.commit(); st.success("User created.")
                    except sqlite3.IntegrityError: st.error("Username already exists.")
                    c.close(); st.rerun()
    with st.expander("Change role / activate user"):
        uid=st.number_input("User ID",1,100000,1); role=st.selectbox("New role",ROLES); active=st.checkbox("Account active",True)
        if st.button("Update user access"):
            if int(uid)==user["id"] and role!="Admin": st.error("You cannot remove your own Admin role here.")
            else:
                c=conn(); c.execute("UPDATE users SET role=?,active=? WHERE id=?",(role,int(active),int(uid))); c.commit(); c.close(); st.success("Access updated."); st.rerun()

def settings_page():
    require("settings"); st.title("⚙️ Settings")
    st.subheader("Plant categories")
    d=qdf("SELECT * FROM categories ORDER BY name"); st.dataframe(d,use_container_width=True,hide_index=True)
    with st.form("catadd"):
        name=st.text_input("New category")
        if st.form_submit_button("Add category"):
            if name.strip():
                c=conn()
                try: c.execute("INSERT INTO categories(name) VALUES(?)",(name.strip(),)); c.commit(); st.success("Category added.")
                except sqlite3.IntegrityError: st.error("Category already exists.")
                c.close(); st.rerun()
    st.caption("Built-in category selection is currently available in the plant form. Custom categories are stored here; select them by extending the category list in app.py.")
    st.subheader("Database backup")
    if st.button("Prepare database backup"):
        st.download_button("Download garden.db",DB_PATH.read_bytes(),file_name="garden_backup.db",mime="application/octet-stream")

routes={"Dashboard":dashboard,"Plants":plants_page,"Garden Locations":locations_page,"Tasks":tasks_page,"Watering":watering_page,"Growth Monitoring":growth_page,"Expenses":expenses_page,"Reports":reports_page,"Profile":profile_page,"User Management":users_page,"Settings":settings_page}
routes[page]()
