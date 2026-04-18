from flask import Flask, render_template, request, redirect, url_for, flash, session, jsonify, send_from_directory
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from functools import wraps
from datetime import datetime, timedelta
import os, json, uuid, csv, io

app = Flask(__name__)
app.config['SECRET_KEY'] = 'motion-robotics-lms-v3-2024'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///lms.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['UPLOAD_FOLDER'] = os.path.join(os.path.dirname(__file__), 'uploads')
app.config['MAX_CONTENT_LENGTH'] = 200 * 1024 * 1024
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
db = SQLAlchemy(app)

ROBOTICS_LEVELS = [
    'Level 1: Mech Tech','Level 2: Electronics','Level 3: Electro Mechanical',
    'Level 4: Digi-Coding','Level 5: Digi-Sense','Level 6: Wireless & IoT',
]

@app.template_filter('from_json')
def from_json_filter(v):
    try: return json.loads(v)
    except: return []

@app.context_processor
def inject_globals():
    setting = SiteSetting.query.first()
    show_demo = setting.show_demo_buttons if setting else True
    return dict(current_user=get_current_user(), ROBOTICS_LEVELS=ROBOTICS_LEVELS, show_demo=show_demo, now=datetime.utcnow())

# ═══════════════════════ MODELS ═══════════════════════════════

class SiteSetting(db.Model):
    id               = db.Column(db.Integer, primary_key=True)
    show_demo_buttons= db.Column(db.Boolean, default=True)
    site_name        = db.Column(db.String(120), default='Motion Robotics LMS')
    contact_email    = db.Column(db.String(120), default='support@motionrobotics.in')

class Institute(db.Model):
    id          = db.Column(db.Integer, primary_key=True)
    name        = db.Column(db.String(120), nullable=False)
    code        = db.Column(db.String(20), unique=True, nullable=False)
    address     = db.Column(db.Text)
    phone       = db.Column(db.String(20))
    email       = db.Column(db.String(120))
    is_active   = db.Column(db.Boolean, default=True)
    created_at  = db.Column(db.DateTime, default=datetime.utcnow)
    # Content access control (JSON list of level names)
    allowed_levels_json = db.Column(db.Text, default='[]')
    access_until        = db.Column(db.DateTime)
    users       = db.relationship('User', backref='institute', cascade='all,delete-orphan')
    classes     = db.relationship('Class', backref='institute', cascade='all,delete-orphan')

    @property
    def allowed_levels(self):
        try: return json.loads(self.allowed_levels_json or '[]')
        except: return []
    @allowed_levels.setter
    def allowed_levels(self, val):
        self.allowed_levels_json = json.dumps(val)

class User(db.Model):
    id            = db.Column(db.Integer, primary_key=True)
    username      = db.Column(db.String(80), unique=True, nullable=False)
    email         = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(200), nullable=False)
    role          = db.Column(db.String(20), nullable=False)  # superadmin/admin/teacher/student
    full_name     = db.Column(db.String(120))
    phone         = db.Column(db.String(20))
    roll_number   = db.Column(db.String(40))
    avatar_color  = db.Column(db.String(20), default='#4F46E5')
    is_active     = db.Column(db.Boolean, default=True)
    created_at    = db.Column(db.DateTime, default=datetime.utcnow)
    institute_id  = db.Column(db.Integer, db.ForeignKey('institute.id'), nullable=True)

    def set_password(self, p): self.password_hash = generate_password_hash(p)
    def check_password(self, p): return check_password_hash(self.password_hash, p)

    @property
    def school_name(self):
        return self.institute.name if self.institute else None

class Class(db.Model):
    id             = db.Column(db.Integer, primary_key=True)
    name           = db.Column(db.String(100), nullable=False)
    institute_id   = db.Column(db.Integer, db.ForeignKey('institute.id'), nullable=False)
    robotics_level = db.Column(db.String(80))
    created_at     = db.Column(db.DateTime, default=datetime.utcnow)
    teacher_classes= db.relationship('TeacherClass', backref='cls', cascade='all,delete-orphan')
    student_classes= db.relationship('StudentClass', backref='cls', cascade='all,delete-orphan')
    unlocks        = db.relationship('ExperimentUnlock', backref='cls', cascade='all,delete-orphan')
    progress       = db.relationship('StudentProgress', backref='cls', cascade='all,delete-orphan')

class TeacherClass(db.Model):
    id         = db.Column(db.Integer, primary_key=True)
    teacher_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    class_id   = db.Column(db.Integer, db.ForeignKey('class.id'), nullable=False)
    teacher    = db.relationship('User', backref='teacher_classes')

class StudentClass(db.Model):
    id         = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    class_id   = db.Column(db.Integer, db.ForeignKey('class.id'), nullable=False)
    student    = db.relationship('User', backref='student_classes')

class Experiment(db.Model):
    id          = db.Column(db.Integer, primary_key=True)
    title       = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text)
    level       = db.Column(db.String(80))
    exp_number  = db.Column(db.Integer, default=0)
    video_url   = db.Column(db.String(500))
    file_path   = db.Column(db.String(300))
    file_name   = db.Column(db.String(200))
    created_at  = db.Column(db.DateTime, default=datetime.utcnow)

class ExperimentUnlock(db.Model):
    id            = db.Column(db.Integer, primary_key=True)
    experiment_id = db.Column(db.Integer, db.ForeignKey('experiment.id'), nullable=False)
    class_id      = db.Column(db.Integer, db.ForeignKey('class.id'), nullable=False)
    teacher_id    = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    deadline      = db.Column(db.DateTime)
    unlocked_at   = db.Column(db.DateTime, default=datetime.utcnow)
    experiment    = db.relationship('Experiment', backref='unlocks')

class StudentProgress(db.Model):
    id            = db.Column(db.Integer, primary_key=True)
    student_id    = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    experiment_id = db.Column(db.Integer, db.ForeignKey('experiment.id'), nullable=False)
    class_id      = db.Column(db.Integer, db.ForeignKey('class.id'), nullable=False)
    status        = db.Column(db.String(20), default='pending')
    submitted_at  = db.Column(db.DateTime, default=datetime.utcnow)
    reviewed_at   = db.Column(db.DateTime)
    student       = db.relationship('User', backref='progress')
    experiment    = db.relationship('Experiment', backref='progress')

class Exam(db.Model):
    id            = db.Column(db.Integer, primary_key=True)
    title         = db.Column(db.String(200), nullable=False)
    level         = db.Column(db.String(80))
    status        = db.Column(db.String(20), default='draft')
    time_limit    = db.Column(db.Integer, default=30)
    passing_score = db.Column(db.Integer, default=60)
    created_at    = db.Column(db.DateTime, default=datetime.utcnow)
    questions     = db.relationship('ExamQuestion', backref='exam', cascade='all,delete-orphan')
    attempts      = db.relationship('ExamAttempt', backref='exam', cascade='all,delete-orphan')

class ExamQuestion(db.Model):
    id            = db.Column(db.Integer, primary_key=True)
    exam_id       = db.Column(db.Integer, db.ForeignKey('exam.id'), nullable=False)
    question_text = db.Column(db.Text, nullable=False)
    options_json  = db.Column(db.Text)
    correct       = db.Column(db.Text)
    points        = db.Column(db.Integer, default=1)
    order_index   = db.Column(db.Integer, default=0)

class ExamAttempt(db.Model):
    id           = db.Column(db.Integer, primary_key=True)
    student_id   = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    exam_id      = db.Column(db.Integer, db.ForeignKey('exam.id'), nullable=False)
    score        = db.Column(db.Float, default=0)
    total        = db.Column(db.Integer, default=0)
    percentage   = db.Column(db.Float, default=0)
    passed       = db.Column(db.Boolean, default=False)
    answers_json = db.Column(db.Text, default='{}')
    completed_at = db.Column(db.DateTime, default=datetime.utcnow)
    student      = db.relationship('User', backref='exam_attempts')

class DigitalBook(db.Model):
    id          = db.Column(db.Integer, primary_key=True)
    title       = db.Column(db.String(200), nullable=False)
    level       = db.Column(db.String(80))
    description = db.Column(db.Text)
    file_path   = db.Column(db.String(300))
    file_name   = db.Column(db.String(200))
    cover_emoji = db.Column(db.String(10), default='📘')
    created_at  = db.Column(db.DateTime, default=datetime.utcnow)

# ═══════════════════════ AUTH ══════════════════════════════════

def login_required(f):
    @wraps(f)
    def d(*a, **kw):
        if 'user_id' not in session:
            flash('Please log in.', 'warning'); return redirect(url_for('login'))
        return f(*a, **kw)
    return d

def role_required(*roles):
    def dec(f):
        @wraps(f)
        def d(*a, **kw):
            if 'user_id' not in session: return redirect(url_for('login'))
            if session.get('role') not in roles:
                flash('Access denied.', 'error'); return redirect(url_for('dashboard'))
            return f(*a, **kw)
        return d
    return dec

def get_current_user():
    if 'user_id' in session: return User.query.get(session['user_id'])
    return None

# ═══════════════════════ PUBLIC ════════════════════════════════

@app.route('/')
def index():
    if 'user_id' in session: return redirect(url_for('dashboard'))
    return render_template('index.html')

@app.route('/dashboard')
@login_required
def dashboard():
    r = session.get('role')
    if r == 'superadmin': return redirect(url_for('sa_dashboard'))
    if r == 'admin':      return redirect(url_for('admin_dashboard'))
    if r == 'teacher':    return redirect(url_for('teacher_dashboard'))
    return redirect(url_for('student_dashboard'))

@app.route('/login', methods=['GET','POST'])
def login():
    role = request.args.get('role','')
    if request.method == 'POST':
        email    = request.form.get('email','').strip()
        password = request.form.get('password','')
        user = User.query.filter_by(email=email).first()
        if user and user.check_password(password) and user.is_active:
            session['user_id']   = user.id
            session['role']      = user.role
            session['full_name'] = user.full_name or user.username
            session['institute_id'] = user.institute_id
            return redirect(url_for('dashboard'))
        flash('Invalid email or password.', 'error')
    return render_template('login.html', role=role)

@app.route('/logout')
def logout():
    session.clear(); return redirect(url_for('index'))

@app.route('/change-password', methods=['GET','POST'])
@login_required
def change_password():
    user = get_current_user()
    if request.method == 'POST':
        current = request.form.get('current_password','')
        new_pw  = request.form.get('new_password','')
        confirm = request.form.get('confirm_password','')
        if not user.check_password(current):
            flash('Current password is incorrect.', 'error')
        elif len(new_pw) < 6:
            flash('New password must be at least 6 characters.', 'error')
        elif new_pw != confirm:
            flash('Passwords do not match.', 'error')
        else:
            user.set_password(new_pw); db.session.commit()
            flash('Password changed successfully! 🔒', 'success')
            return redirect(url_for('dashboard'))
    return render_template('change_password.html')

# ═══════════════════════ BULK UPLOAD HELPER ════════════════════

def parse_bulk_upload(file_storage):
    """Parse CSV or XLS/XLSX, return list of dicts with columns as keys"""
    filename = file_storage.filename.lower()
    rows = []
    if filename.endswith('.csv'):
        content = file_storage.read().decode('utf-8', errors='ignore')
        reader = csv.DictReader(io.StringIO(content))
        for row in reader:
            rows.append({k.strip().lower(): v.strip() for k,v in row.items()})
    elif filename.endswith(('.xls','.xlsx')):
        try:
            import openpyxl
            wb = openpyxl.load_workbook(file_storage, read_only=True, data_only=True)
            ws = wb.active
            headers = [str(c.value).strip().lower() if c.value else '' for c in next(ws.iter_rows(min_row=1,max_row=1))]
            for row in ws.iter_rows(min_row=2, values_only=True):
                d = {headers[i]: (str(v).strip() if v is not None else '') for i,v in enumerate(row)}
                rows.append(d)
        except ImportError:
            return None, 'openpyxl not installed. Use pip install openpyxl or upload CSV.'
    else:
        return None, 'Unsupported file format. Use .csv or .xlsx'
    return rows, None

def random_color():
    import random
    return random.choice(['#4F46E5','#0EA5E9','#10B981','#F59E0B','#EF4444','#8B5CF6','#EC4899','#14B8A6'])

def make_username(email):
    import random
    return email.split('@')[0] + str(random.randint(10,99))

# ════════════════════════ SUPER ADMIN ═════════════════════════

@app.route('/superadmin')
@role_required('superadmin')
def sa_dashboard():
    institutes = Institute.query.all()
    stats = dict(
        total_institutes = Institute.query.count(),
        active_institutes= Institute.query.filter_by(is_active=True).count(),
        total_admins     = User.query.filter_by(role='admin').count(),
        total_teachers   = User.query.filter_by(role='teacher').count(),
        total_students   = User.query.filter_by(role='student').count(),
        total_exams      = Exam.query.count(),
        total_experiments= Experiment.query.count(),
    )
    return render_template('superadmin/dashboard.html', institutes=institutes, **stats)

@app.route('/superadmin/institutes')
@role_required('superadmin')
def sa_institutes():
    institutes = Institute.query.order_by(Institute.created_at.desc()).all()
    return render_template('superadmin/institutes.html', institutes=institutes)

@app.route('/superadmin/institutes/add', methods=['POST'])
@role_required('superadmin')
def sa_add_institute():
    name  = request.form.get('name','').strip()
    code  = request.form.get('code','').strip().upper()
    addr  = request.form.get('address','').strip()
    phone = request.form.get('phone','').strip()
    email = request.form.get('email','').strip()
    levels= request.form.getlist('allowed_levels')
    until_str = request.form.get('access_until','').strip()
    until = None
    if until_str:
        try: until = datetime.fromisoformat(until_str)
        except: pass
    if Institute.query.filter_by(code=code).first():
        flash('Institute code already exists.','error')
        return redirect(url_for('sa_institutes'))
    inst = Institute(name=name, code=code, address=addr, phone=phone, email=email, access_until=until)
    inst.allowed_levels = levels
    db.session.add(inst); db.session.commit()
    flash(f'Institute "{name}" created! 🏫','success')
    return redirect(url_for('sa_institutes'))

@app.route('/superadmin/institutes/<int:iid>/toggle', methods=['POST'])
@role_required('superadmin')
def sa_toggle_institute(iid):
    inst = Institute.query.get_or_404(iid)
    inst.is_active = not inst.is_active; db.session.commit()
    flash(f'Institute {"activated" if inst.is_active else "deactivated"}.','success')
    return redirect(url_for('sa_institutes'))

@app.route('/superadmin/institutes/<int:iid>/delete', methods=['POST'])
@role_required('superadmin')
def sa_delete_institute(iid):
    inst = Institute.query.get_or_404(iid); db.session.delete(inst); db.session.commit()
    flash('Institute deleted.','success')
    return redirect(url_for('sa_institutes'))

@app.route('/superadmin/institutes/<int:iid>/access', methods=['POST'])
@role_required('superadmin')
def sa_set_access(iid):
    inst = Institute.query.get_or_404(iid)
    inst.allowed_levels = request.form.getlist('allowed_levels')
    until_str = request.form.get('access_until','').strip()
    if until_str:
        try: inst.access_until = datetime.fromisoformat(until_str)
        except: pass
    else:
        inst.access_until = None
    db.session.commit(); flash('Access updated!','success')
    return redirect(url_for('sa_institutes'))

@app.route('/superadmin/users')
@role_required('superadmin')
def sa_users():
    role_f = request.args.get('role','')
    inst_f = request.args.get('institute_id','')
    q      = request.args.get('q','')
    query  = User.query.filter(User.role != 'superadmin')
    if role_f:     query = query.filter_by(role=role_f)
    if inst_f:     query = query.filter_by(institute_id=int(inst_f))
    if q: query = query.filter(User.full_name.contains(q)|User.email.contains(q))
    users      = query.order_by(User.created_at.desc()).all()
    institutes = Institute.query.all()
    return render_template('superadmin/users.html', users=users, institutes=institutes,
                           role_f=role_f, inst_f=inst_f, q=q)

@app.route('/superadmin/users/add', methods=['POST'])
@role_required('superadmin')
def sa_add_user():
    full_name    = request.form.get('full_name','').strip()
    email        = request.form.get('email','').strip()
    password     = request.form.get('password','')
    role         = request.form.get('role','admin')
    institute_id = request.form.get('institute_id') or None
    if User.query.filter_by(email=email).first():
        flash('Email already exists.','error')
        return redirect(url_for('sa_users'))
    u = User(username=make_username(email), email=email, role=role,
             full_name=full_name, avatar_color=random_color(),
             institute_id=int(institute_id) if institute_id else None)
    u.set_password(password); db.session.add(u); db.session.commit()
    flash(f'User {full_name} created!','success')
    return redirect(url_for('sa_users'))

@app.route('/superadmin/users/bulk', methods=['POST'])
@role_required('superadmin')
def sa_bulk_users():
    f = request.files.get('bulk_file')
    role = request.form.get('role','admin')
    institute_id = request.form.get('institute_id') or None
    if not f: flash('No file selected.','error'); return redirect(url_for('sa_users'))
    rows, err = parse_bulk_upload(f)
    if err: flash(err,'error'); return redirect(url_for('sa_users'))
    created = 0
    for row in rows:
        email = row.get('email','').strip()
        full_name = row.get('full_name', row.get('name','')).strip()
        password  = row.get('password','Pass@123')
        if not email or User.query.filter_by(email=email).first(): continue
        u = User(username=make_username(email), email=email, role=role,
                 full_name=full_name, avatar_color=random_color(),
                 institute_id=int(institute_id) if institute_id else None)
        u.set_password(password); db.session.add(u); created += 1
    db.session.commit()
    flash(f'{created} users created from file!','success')
    return redirect(url_for('sa_users'))

@app.route('/superadmin/users/<int:uid>/delete', methods=['POST'])
@role_required('superadmin')
def sa_delete_user(uid):
    u = User.query.get_or_404(uid); db.session.delete(u); db.session.commit()
    flash('User deleted.','success'); return redirect(url_for('sa_users'))

@app.route('/superadmin/users/<int:uid>/toggle', methods=['POST'])
@role_required('superadmin')
def sa_toggle_user(uid):
    u = User.query.get_or_404(uid)
    u.is_active = not u.is_active; db.session.commit()
    flash(f'User {"activated" if u.is_active else "deactivated"}.','success')
    return redirect(url_for('sa_users'))

@app.route('/superadmin/users/<int:uid>/reset-password', methods=['POST'])
@role_required('superadmin')
def sa_reset_password(uid):
    u = User.query.get_or_404(uid)
    new_pw = request.form.get('new_password','')
    if len(new_pw) < 6: flash('Password too short.','error')
    else:
        u.set_password(new_pw); db.session.commit()
        flash(f'Password reset for {u.full_name or u.email}.','success')
    return redirect(url_for('sa_users'))

@app.route('/superadmin/courses', methods=['GET','POST'])
@role_required('superadmin')
def sa_courses():
    level_filter = request.args.get('level','')
    query = Experiment.query
    if level_filter: query = query.filter_by(level=level_filter)
    experiments = query.order_by(Experiment.level, Experiment.exp_number).all()
    books = DigitalBook.query.order_by(DigitalBook.level).all()
    return render_template('superadmin/courses.html', experiments=experiments,
                           books=books, level_filter=level_filter)

@app.route('/superadmin/courses/experiment/add', methods=['POST'])
@role_required('superadmin')
def sa_add_experiment():
    title = request.form.get('title','').strip()
    desc  = request.form.get('description','').strip()
    level = request.form.get('level','')
    exp_number = int(request.form.get('exp_number',0) or 0)
    video_url  = request.form.get('video_url','').strip()
    fp = fn = None
    if 'file' in request.files:
        fi = request.files['file']
        if fi and fi.filename:
            fname = secure_filename(f'{uuid.uuid4()}_{fi.filename}')
            fi.save(os.path.join(app.config['UPLOAD_FOLDER'], fname))
            fp = fname; fn = fi.filename
    e = Experiment(title=title, description=desc, level=level,
                   exp_number=exp_number, video_url=video_url, file_path=fp, file_name=fn)
    db.session.add(e); db.session.commit()
    flash(f'Experiment added!','success')
    return redirect(url_for('sa_courses'))

@app.route('/superadmin/courses/experiment/<int:eid>/delete', methods=['POST'])
@role_required('superadmin')
def sa_delete_experiment(eid):
    e = Experiment.query.get_or_404(eid); db.session.delete(e); db.session.commit()
    flash('Experiment deleted.','success'); return redirect(url_for('sa_courses'))

@app.route('/superadmin/courses/book/add', methods=['POST'])
@role_required('superadmin')
def sa_add_book():
    title = request.form.get('title','').strip()
    level = request.form.get('level','')
    emoji = request.form.get('cover_emoji','📘')
    fp = fn = None
    if 'file' in request.files:
        fi = request.files['file']
        if fi and fi.filename:
            fname = secure_filename(f'{uuid.uuid4()}_{fi.filename}')
            fi.save(os.path.join(app.config['UPLOAD_FOLDER'], fname))
            fp = fname; fn = fi.filename
    b = DigitalBook(title=title, level=level, cover_emoji=emoji, file_path=fp, file_name=fn)
    db.session.add(b); db.session.commit()
    flash('Book added!','success'); return redirect(url_for('sa_courses'))

@app.route('/superadmin/exams')
@role_required('superadmin')
def sa_exams():
    exams = Exam.query.order_by(Exam.created_at.desc()).all()
    return render_template('superadmin/exams.html', exams=exams)

@app.route('/superadmin/exams/add', methods=['POST'])
@role_required('superadmin')
def sa_add_exam():
    title = request.form.get('title','').strip()
    level = request.form.get('level','')
    tl    = int(request.form.get('time_limit',30) or 30)
    ps    = int(request.form.get('passing_score',60) or 60)
    e = Exam(title=title, level=level, time_limit=tl, passing_score=ps)
    db.session.add(e); db.session.commit()
    flash(f'Exam created!','success')
    return redirect(url_for('sa_exam_detail', eid=e.id))

@app.route('/superadmin/exams/<int:eid>')
@role_required('superadmin')
def sa_exam_detail(eid):
    exam = Exam.query.get_or_404(eid)
    return render_template('superadmin/exam_detail.html', exam=exam)

@app.route('/superadmin/exams/<int:eid>/question/add', methods=['POST'])
@role_required('superadmin')
def sa_add_question(eid):
    qtext   = request.form.get('question_text','').strip()
    correct = request.form.get('correct_answer','').strip()
    options = [request.form.get(f'opt_{i}','').strip() for i in range(1,5)]
    options = [o for o in options if o]
    count   = ExamQuestion.query.filter_by(exam_id=eid).count()
    q = ExamQuestion(exam_id=eid, question_text=qtext,
                     options_json=json.dumps(options), correct=correct, order_index=count)
    db.session.add(q); db.session.commit()
    flash('Question added!','success')
    return redirect(url_for('sa_exam_detail', eid=eid))

@app.route('/superadmin/exams/<int:eid>/publish', methods=['POST'])
@role_required('superadmin')
def sa_publish_exam(eid):
    e = Exam.query.get_or_404(eid)
    e.status = 'published' if e.status=='draft' else 'draft'
    db.session.commit(); flash('Exam status updated!','success')
    return redirect(url_for('sa_exams'))

@app.route('/superadmin/exams/<int:eid>/delete', methods=['POST'])
@role_required('superadmin')
def sa_delete_exam(eid):
    e = Exam.query.get_or_404(eid); db.session.delete(e); db.session.commit()
    flash('Exam deleted.','success'); return redirect(url_for('sa_exams'))

@app.route('/superadmin/certificates')
@role_required('superadmin')
def sa_certificates():
    # Find students who passed all experiments in their level
    students = User.query.filter_by(role='student').all()
    cert_data = []
    for s in students:
        sc = StudentClass.query.filter_by(student_id=s.id).first()
        if not sc or not sc.cls.robotics_level: continue
        level = sc.cls.robotics_level
        total = Experiment.query.filter_by(level=level).count()
        approved = StudentProgress.query.filter_by(student_id=s.id, status='approved').count()
        passed_exams = ExamAttempt.query.filter_by(student_id=s.id, passed=True).count()
        eligible = total > 0 and approved >= total and passed_exams > 0
        cert_data.append(dict(student=s, cls=sc.cls, level=level,
                               approved=approved, total=total,
                               passed_exams=passed_exams, eligible=eligible))
    return render_template('superadmin/certificates.html', cert_data=cert_data)

@app.route('/superadmin/reports')
@role_required('superadmin')
def sa_reports():
    attempts  = ExamAttempt.query.order_by(ExamAttempt.completed_at.desc()).all()
    progress  = StudentProgress.query.filter_by(status='approved').order_by(StudentProgress.submitted_at.desc()).all()
    institutes= Institute.query.all()
    return render_template('superadmin/reports.html', attempts=attempts, progress=progress, institutes=institutes)

@app.route('/superadmin/settings', methods=['GET','POST'])
@role_required('superadmin')
def sa_settings():
    setting = SiteSetting.query.first()
    if not setting:
        setting = SiteSetting(); db.session.add(setting); db.session.commit()
    if request.method == 'POST':
        setting.site_name      = request.form.get('site_name', setting.site_name)
        setting.contact_email  = request.form.get('contact_email', setting.contact_email)
        setting.show_demo_buttons = 'show_demo' in request.form
        db.session.commit(); flash('Settings saved!','success')
    return render_template('superadmin/settings.html', setting=setting)

# ════════════════════════ ADMIN ════════════════════════════════

@app.route('/admin')
@role_required('admin')
def admin_dashboard():
    admin = get_current_user()
    iid   = admin.institute_id
    inst  = Institute.query.get(iid) if iid else None
    stats = dict(
        total_classes  = Class.query.filter_by(institute_id=iid).count() if iid else 0,
        total_teachers = User.query.filter_by(role='teacher', institute_id=iid).count() if iid else 0,
        total_students = User.query.filter_by(role='student', institute_id=iid).count() if iid else 0,
        total_exams    = Exam.query.count(),
    )
    recent_students = User.query.filter_by(role='student', institute_id=iid).order_by(User.created_at.desc()).limit(5).all() if iid else []
    return render_template('admin/dashboard.html', inst=inst, recent_students=recent_students, **stats)

@app.route('/admin/classes')
@role_required('admin')
def admin_classes():
    iid     = get_current_user().institute_id
    inst    = Institute.query.get(iid) if iid else None
    classes = Class.query.filter_by(institute_id=iid).order_by(Class.created_at.desc()).all() if iid else []
    allowed = inst.allowed_levels if inst else ROBOTICS_LEVELS
    stats = dict(
        total_classes  = len(classes),
        with_level     = sum(1 for c in classes if c.robotics_level),
        total_students = StudentClass.query.filter(StudentClass.class_id.in_([c.id for c in classes])).count() if classes else 0,
    )
    return render_template('admin/classes.html', classes=classes, allowed_levels=allowed, **stats)

@app.route('/admin/classes/add', methods=['POST'])
@role_required('admin')
def admin_add_class():
    iid   = get_current_user().institute_id
    name  = request.form.get('name','').strip()
    level = request.form.get('level','') or None
    if name:
        c = Class(name=name, institute_id=iid, robotics_level=level)
        db.session.add(c); db.session.commit()
        flash(f'Class "{name}" created!','success')
    return redirect(url_for('admin_classes'))

@app.route('/admin/classes/<int:cid>/level', methods=['POST'])
@role_required('admin')
def admin_set_class_level(cid):
    c = Class.query.get_or_404(cid)
    c.robotics_level = request.form.get('level') or None
    db.session.commit(); flash('Level updated!','success')
    return redirect(url_for('admin_classes'))

@app.route('/admin/classes/<int:cid>/delete', methods=['POST'])
@role_required('admin')
def admin_delete_class(cid):
    c = Class.query.get_or_404(cid); db.session.delete(c); db.session.commit()
    flash('Class deleted.','success'); return redirect(url_for('admin_classes'))

@app.route('/admin/teachers')
@role_required('admin')
def admin_teachers():
    iid      = get_current_user().institute_id
    q        = request.args.get('q','')
    query    = User.query.filter_by(role='teacher', institute_id=iid)
    if q: query = query.filter(User.full_name.contains(q)|User.email.contains(q))
    teachers = query.order_by(User.created_at.desc()).all()
    classes  = Class.query.filter_by(institute_id=iid).all()
    stats    = dict(total_teachers=len(teachers), classes_assigned=TeacherClass.query.count())
    return render_template('admin/teachers.html', teachers=teachers, classes=classes, q=q, **stats)

@app.route('/admin/teachers/add', methods=['POST'])
@role_required('admin')
def admin_add_teacher():
    iid       = get_current_user().institute_id
    full_name = request.form.get('full_name','').strip()
    email     = request.form.get('email','').strip()
    password  = request.form.get('password','')
    phone     = request.form.get('phone','').strip()
    class_ids = request.form.getlist('class_ids')
    if User.query.filter_by(email=email).first():
        flash('Email exists.','error'); return redirect(url_for('admin_teachers'))
    t = User(username=make_username(email), email=email, role='teacher',
             full_name=full_name, phone=phone, institute_id=iid, avatar_color=random_color())
    t.set_password(password); db.session.add(t); db.session.flush()
    for cid in class_ids: db.session.add(TeacherClass(teacher_id=t.id, class_id=int(cid)))
    db.session.commit(); flash(f'Teacher {full_name} added!','success')
    return redirect(url_for('admin_teachers'))

@app.route('/admin/teachers/bulk', methods=['POST'])
@role_required('admin')
def admin_bulk_teachers():
    iid = get_current_user().institute_id
    f   = request.files.get('bulk_file')
    if not f: flash('No file.','error'); return redirect(url_for('admin_teachers'))
    rows, err = parse_bulk_upload(f)
    if err: flash(err,'error'); return redirect(url_for('admin_teachers'))
    created = 0
    for row in rows:
        email = row.get('email','').strip()
        full_name = row.get('full_name', row.get('name','')).strip()
        password  = row.get('password','Pass@123')
        if not email or User.query.filter_by(email=email).first(): continue
        u = User(username=make_username(email), email=email, role='teacher',
                 full_name=full_name, institute_id=iid, avatar_color=random_color())
        u.set_password(password); db.session.add(u); created += 1
    db.session.commit(); flash(f'{created} teachers imported!','success')
    return redirect(url_for('admin_teachers'))

@app.route('/admin/teachers/<int:tid>/delete', methods=['POST'])
@role_required('admin')
def admin_delete_teacher(tid):
    t = User.query.get_or_404(tid); db.session.delete(t); db.session.commit()
    flash('Teacher deleted.','success'); return redirect(url_for('admin_teachers'))

@app.route('/admin/teachers/<int:tid>/reset-password', methods=['POST'])
@role_required('admin')
def admin_reset_teacher_pwd(tid):
    t = User.query.get_or_404(tid)
    pw = request.form.get('new_password','')
    if len(pw) < 6: flash('Password too short.','error')
    else: t.set_password(pw); db.session.commit(); flash('Password reset!','success')
    return redirect(url_for('admin_teachers'))

@app.route('/admin/students')
@role_required('admin')
def admin_students():
    iid      = get_current_user().institute_id
    q        = request.args.get('q','')
    query    = User.query.filter_by(role='student', institute_id=iid)
    if q: query = query.filter(User.full_name.contains(q)|User.email.contains(q)|User.roll_number.contains(q))
    students = query.order_by(User.created_at.desc()).all()
    classes  = Class.query.filter_by(institute_id=iid).all()
    stats    = dict(total_students=len(students), classes_count=len(classes))
    return render_template('admin/students.html', students=students, classes=classes, q=q, **stats)

@app.route('/admin/students/add', methods=['POST'])
@role_required('admin')
def admin_add_student():
    iid         = get_current_user().institute_id
    full_name   = request.form.get('full_name','').strip()
    email       = request.form.get('email','').strip()
    password    = request.form.get('password','')
    roll_number = request.form.get('roll_number','').strip()
    class_id    = request.form.get('class_id','')
    if User.query.filter_by(email=email).first():
        flash('Email exists.','error'); return redirect(url_for('admin_students'))
    s = User(username=make_username(email), email=email, role='student',
             full_name=full_name, roll_number=roll_number,
             institute_id=iid, avatar_color=random_color())
    s.set_password(password); db.session.add(s); db.session.flush()
    if class_id: db.session.add(StudentClass(student_id=s.id, class_id=int(class_id)))
    db.session.commit(); flash(f'Student {full_name} added!','success')
    return redirect(url_for('admin_students'))

@app.route('/admin/students/bulk', methods=['POST'])
@role_required('admin')
def admin_bulk_students():
    iid = get_current_user().institute_id
    f   = request.files.get('bulk_file')
    class_id = request.form.get('class_id','')
    if not f: flash('No file.','error'); return redirect(url_for('admin_students'))
    rows, err = parse_bulk_upload(f)
    if err: flash(err,'error'); return redirect(url_for('admin_students'))
    created = 0
    for row in rows:
        email       = row.get('email','').strip()
        full_name   = row.get('full_name', row.get('name','')).strip()
        password    = row.get('password','Pass@123')
        roll_number = row.get('roll_number', row.get('roll',''))
        if not email or User.query.filter_by(email=email).first(): continue
        s = User(username=make_username(email), email=email, role='student',
                 full_name=full_name, roll_number=roll_number,
                 institute_id=iid, avatar_color=random_color())
        s.set_password(password); db.session.add(s); db.session.flush()
        if class_id: db.session.add(StudentClass(student_id=s.id, class_id=int(class_id)))
        created += 1
    db.session.commit(); flash(f'{created} students imported!','success')
    return redirect(url_for('admin_students'))

@app.route('/admin/students/<int:sid>/delete', methods=['POST'])
@role_required('admin')
def admin_delete_student(sid):
    s = User.query.get_or_404(sid); db.session.delete(s); db.session.commit()
    flash('Student deleted.','success'); return redirect(url_for('admin_students'))

@app.route('/admin/students/<int:sid>/reset-password', methods=['POST'])
@role_required('admin')
def admin_reset_student_pwd(sid):
    s = User.query.get_or_404(sid)
    pw = request.form.get('new_password','')
    if len(pw) < 6: flash('Password too short.','error')
    else: s.set_password(pw); db.session.commit(); flash('Password reset!','success')
    return redirect(url_for('admin_students'))

@app.route('/admin/courses')
@role_required('admin')
def admin_courses():
    admin = get_current_user()
    inst  = Institute.query.get(admin.institute_id) if admin.institute_id else None
    allowed = inst.allowed_levels if inst else ROBOTICS_LEVELS
    level_filter = request.args.get('level','')
    query = Experiment.query.filter(Experiment.level.in_(allowed))
    if level_filter: query = query.filter_by(level=level_filter)
    experiments = query.order_by(Experiment.level, Experiment.exp_number).all()
    books = DigitalBook.query.filter(DigitalBook.level.in_(allowed)).all()
    return render_template('admin/courses.html', experiments=experiments, books=books,
                           level_filter=level_filter, allowed_levels=allowed)

@app.route('/admin/exams')
@role_required('admin')
def admin_exams():
    admin = get_current_user()
    inst  = Institute.query.get(admin.institute_id) if admin.institute_id else None
    allowed = inst.allowed_levels if inst else ROBOTICS_LEVELS
    exams = Exam.query.filter(Exam.level.in_(allowed)).order_by(Exam.created_at.desc()).all()
    stats = dict(total_exams=len(exams),
                 upcoming=0,
                 completed=ExamAttempt.query.count())
    return render_template('admin/exams.html', exams=exams, **stats)

@app.route('/admin/exams/<int:eid>')
@role_required('admin')
def admin_exam_detail(eid):
    exam = Exam.query.get_or_404(eid)
    return render_template('admin/exam_detail.html', exam=exam)

@app.route('/admin/exams/<int:eid>/publish', methods=['POST'])
@role_required('admin')
def admin_publish_exam(eid):
    e = Exam.query.get_or_404(eid)
    e.status = 'published' if e.status=='draft' else 'draft'
    db.session.commit(); flash('Exam updated!','success')
    return redirect(url_for('admin_exams'))

@app.route('/admin/exams/<int:eid>/question/add', methods=['POST'])
@role_required('admin')
def admin_add_question(eid):
    qtext   = request.form.get('question_text','').strip()
    correct = request.form.get('correct_answer','').strip()
    options = [request.form.get(f'opt_{i}','').strip() for i in range(1,5)]
    options = [o for o in options if o]
    count   = ExamQuestion.query.filter_by(exam_id=eid).count()
    q = ExamQuestion(exam_id=eid, question_text=qtext,
                     options_json=json.dumps(options), correct=correct, order_index=count)
    db.session.add(q); db.session.commit(); flash('Question added!','success')
    return redirect(url_for('admin_exam_detail', eid=eid))

@app.route('/admin/reports')
@role_required('admin')
def admin_reports():
    iid      = get_current_user().institute_id
    classes  = Class.query.filter_by(institute_id=iid).all() if iid else []
    cids     = [c.id for c in classes]
    attempts = (ExamAttempt.query.join(User, ExamAttempt.student_id==User.id)
                .filter(User.institute_id==iid).order_by(ExamAttempt.completed_at.desc()).all()) if iid else []
    progress = (StudentProgress.query.filter(StudentProgress.class_id.in_(cids))
                .filter_by(status='approved').order_by(StudentProgress.submitted_at.desc()).all()) if cids else []
    return render_template('admin/reports.html', attempts=attempts, progress=progress)

@app.route('/admin/settings', methods=['GET','POST'])
@role_required('admin')
def admin_settings():
    setting = SiteSetting.query.first()
    if not setting: setting = SiteSetting(); db.session.add(setting); db.session.commit()
    if request.method == 'POST':
        setting.show_demo_buttons = 'show_demo' in request.form
        db.session.commit(); flash('Settings saved!','success')
    return render_template('admin/settings.html', setting=setting)

# ════════════════════════ TEACHER ══════════════════════════════

@app.route('/teacher')
@role_required('teacher')
def teacher_dashboard():
    teacher = get_current_user()
    my_classes = [tc.cls for tc in teacher.teacher_classes]
    class_ids  = [c.id for c in my_classes]
    total_students = StudentClass.query.filter(StudentClass.class_id.in_(class_ids)).count() if class_ids else 0
    total_exps = sum(Experiment.query.filter_by(level=c.robotics_level).count() for c in my_classes if c.robotics_level)
    pending = StudentProgress.query.filter(StudentProgress.class_id.in_(class_ids), StudentProgress.status=='pending').all() if class_ids else []
    class_data = []
    for c in my_classes:
        students_in = StudentClass.query.filter_by(class_id=c.id).count()
        unlocked    = ExperimentUnlock.query.filter_by(class_id=c.id, teacher_id=teacher.id).count()
        total_exp   = Experiment.query.filter_by(level=c.robotics_level).count() if c.robotics_level else 0
        approved    = StudentProgress.query.filter_by(class_id=c.id, status='approved').count()
        pend_count  = StudentProgress.query.filter_by(class_id=c.id, status='pending').count()
        class_data.append(dict(cls=c, students=students_in, unlocked=unlocked,
                               total_exp=total_exp, approved=approved, pend_count=pend_count,
                               completions=approved))
    return render_template('teacher/dashboard.html', my_classes=class_data,
                           total_students=total_students, total_exps=total_exps, pending=pending)

@app.route('/teacher/class/<int:cid>/experiments')
@role_required('teacher')
def teacher_class_experiments(cid):
    teacher = get_current_user()
    cls = Class.query.get_or_404(cid)
    # Check institute access
    inst = Institute.query.get(teacher.institute_id) if teacher.institute_id else None
    allowed = inst.allowed_levels if inst else ROBOTICS_LEVELS
    experiments = Experiment.query.filter_by(level=cls.robotics_level).filter(
        Experiment.level.in_(allowed)).order_by(Experiment.exp_number).all() if cls.robotics_level else []
    unlocked_ids = {u.experiment_id for u in ExperimentUnlock.query.filter_by(class_id=cid, teacher_id=teacher.id).all()}
    exp_data = []
    for e in experiments:
        unlock_obj = ExperimentUnlock.query.filter_by(experiment_id=e.id, class_id=cid).first()
        exp_data.append(dict(exp=e, is_unlocked=e.id in unlocked_ids, unlock=unlock_obj))
    return render_template('teacher/experiments.html', cls=cls, exp_data=exp_data)

@app.route('/teacher/class/<int:cid>/experiment/<int:eid>/unlock', methods=['POST'])
@role_required('teacher')
def teacher_unlock_experiment(cid, eid):
    teacher = get_current_user()
    deadline_str = request.form.get('deadline','').strip()
    deadline = None
    if deadline_str:
        try: deadline = datetime.fromisoformat(deadline_str)
        except: pass
    if not ExperimentUnlock.query.filter_by(experiment_id=eid, class_id=cid).first():
        u = ExperimentUnlock(experiment_id=eid, class_id=cid, teacher_id=teacher.id, deadline=deadline)
        db.session.add(u); db.session.commit(); flash('Experiment unlocked!','success')
    return redirect(url_for('teacher_class_experiments', cid=cid))

@app.route('/teacher/class/<int:cid>/experiment/<int:eid>/lock', methods=['POST'])
@role_required('teacher')
def teacher_lock_experiment(cid, eid):
    u = ExperimentUnlock.query.filter_by(experiment_id=eid, class_id=cid).first()
    if u: db.session.delete(u); db.session.commit(); flash('Locked.','success')
    return redirect(url_for('teacher_class_experiments', cid=cid))

@app.route('/teacher/progress/<int:pid>/approve', methods=['POST'])
@role_required('teacher')
def teacher_approve_progress(pid):
    p = StudentProgress.query.get_or_404(pid)
    p.status = 'approved'; p.reviewed_at = datetime.utcnow()
    db.session.commit(); flash('Approved!','success')
    return redirect(url_for('teacher_dashboard'))

@app.route('/teacher/progress/<int:pid>/reject', methods=['POST'])
@role_required('teacher')
def teacher_reject_progress(pid):
    p = StudentProgress.query.get_or_404(pid)
    p.status = 'rejected'; p.reviewed_at = datetime.utcnow()
    db.session.commit(); flash('Rejected.','info')
    return redirect(url_for('teacher_dashboard'))

@app.route('/teacher/class/<int:cid>/reports')
@role_required('teacher')
def teacher_reports(cid):
    cls = Class.query.get_or_404(cid)
    students = [sc.student for sc in StudentClass.query.filter_by(class_id=cid).all()]
    progress = StudentProgress.query.filter_by(class_id=cid).order_by(StudentProgress.submitted_at.desc()).all()
    return render_template('teacher/reports.html', cls=cls, students=students, progress=progress)

# ════════════════════════ STUDENT ══════════════════════════════

@app.route('/student')
@role_required('student')
def student_dashboard():
    student = get_current_user()
    sc = StudentClass.query.filter_by(student_id=student.id).first()
    cls = sc.cls if sc else None
    level = cls.robotics_level if cls else None
    inst = Institute.query.get(student.institute_id) if student.institute_id else None
    allowed = inst.allowed_levels if inst else ROBOTICS_LEVELS
    can_access = level in allowed if level else False
    total_exp  = Experiment.query.filter_by(level=level).count() if level and can_access else 0
    unlocked   = ExperimentUnlock.query.filter_by(class_id=cls.id).count() if cls else 0
    approved   = StudentProgress.query.filter_by(student_id=student.id, status='approved').count()
    pending    = StudentProgress.query.filter_by(student_id=student.id, status='pending').count()
    progress_pct = round(approved/total_exp*100, 1) if total_exp else 0
    return render_template('student/dashboard.html', cls=cls, level=level,
                           total_exp=total_exp, unlocked=unlocked, approved=approved,
                           pending=pending, progress_pct=progress_pct, can_access=can_access)

@app.route('/student/experiments')
@role_required('student')
def student_experiments():
    student = get_current_user()
    sc = StudentClass.query.filter_by(student_id=student.id).first()
    cls = sc.cls if sc else None
    if not cls: return render_template('student/experiments.html', cls=None, exp_data=[])
    unlocked_exps = (db.session.query(Experiment)
        .join(ExperimentUnlock, ExperimentUnlock.experiment_id==Experiment.id)
        .filter(ExperimentUnlock.class_id==cls.id)
        .order_by(Experiment.exp_number).all())
    approved_ids = {p.experiment_id for p in StudentProgress.query.filter_by(student_id=student.id, status='approved').all()}
    pending_ids  = {p.experiment_id for p in StudentProgress.query.filter_by(student_id=student.id, status='pending').all()}
    exp_data = [dict(exp=e, unlock=ExperimentUnlock.query.filter_by(experiment_id=e.id, class_id=cls.id).first(),
                     is_approved=e.id in approved_ids, is_pending=e.id in pending_ids) for e in unlocked_exps]
    return render_template('student/experiments.html', cls=cls, exp_data=exp_data)

@app.route('/student/experiments/<int:eid>/submit', methods=['POST'])
@role_required('student')
def student_submit_experiment(eid):
    student = get_current_user()
    sc = StudentClass.query.filter_by(student_id=student.id).first()
    if not sc: return redirect(url_for('student_experiments'))
    if not StudentProgress.query.filter_by(student_id=student.id, experiment_id=eid).first():
        p = StudentProgress(student_id=student.id, experiment_id=eid, class_id=sc.class_id)
        db.session.add(p); db.session.commit(); flash('Submitted!','success')
    return redirect(url_for('student_experiments'))

@app.route('/student/books')
@role_required('student')
def student_books():
    student = get_current_user()
    sc = StudentClass.query.filter_by(student_id=student.id).first()
    level = sc.cls.robotics_level if sc and sc.cls else None
    books = DigitalBook.query.filter_by(level=level).all() if level else []
    return render_template('student/books.html', books=books, level=level)

@app.route('/student/exams')
@role_required('student')
def student_exams():
    student = get_current_user()
    sc = StudentClass.query.filter_by(student_id=student.id).first()
    level = sc.cls.robotics_level if sc and sc.cls else None
    exams = Exam.query.filter_by(level=level, status='published').all() if level else []
    attempted_ids = {a.exam_id for a in ExamAttempt.query.filter_by(student_id=student.id).all()}
    return render_template('student/exams.html', exams=exams, attempted_ids=attempted_ids)

@app.route('/student/exams/<int:eid>/take')
@role_required('student')
def student_take_exam(eid):
    exam = Exam.query.get_or_404(eid)
    student = get_current_user()
    existing = ExamAttempt.query.filter_by(student_id=student.id, exam_id=eid).first()
    qs = sorted(exam.questions, key=lambda x: x.order_index)
    for q in qs: q.options_list = json.loads(q.options_json or '[]')
    return render_template('student/take_exam.html', exam=exam, questions=qs, existing=existing)

@app.route('/student/exams/<int:eid>/submit', methods=['POST'])
@role_required('student')
def student_submit_exam(eid):
    exam = Exam.query.get_or_404(eid)
    student = get_current_user()
    answers = {}; score = 0
    total = sum(q.points for q in exam.questions)
    for q in exam.questions:
        ans = request.form.get(f'q_{q.id}','').strip()
        answers[str(q.id)] = ans
        if ans.lower() == q.correct.lower(): score += q.points
    pct = round(score/total*100, 1) if total else 0
    passed = pct >= exam.passing_score
    a = ExamAttempt(student_id=student.id, exam_id=eid, score=score,
                    total=total, percentage=pct, passed=passed, answers_json=json.dumps(answers))
    db.session.add(a); db.session.commit()
    return redirect(url_for('student_exam_result', aid=a.id))

@app.route('/student/results')
@role_required('student')
def student_results():
    student = get_current_user()
    attempts = ExamAttempt.query.filter_by(student_id=student.id).order_by(ExamAttempt.completed_at.desc()).all()
    return render_template('student/results.html', attempts=attempts)

@app.route('/student/results/<int:aid>')
@role_required('student')
def student_exam_result(aid):
    attempt = ExamAttempt.query.get_or_404(aid)
    answers = json.loads(attempt.answers_json or '{}')
    questions = sorted(attempt.exam.questions, key=lambda x: x.order_index)
    for q in questions:
        q.student_answer = answers.get(str(q.id),'')
        q.is_correct = q.student_answer.lower() == q.correct.lower()
        q.options_list = json.loads(q.options_json or '[]')
    return render_template('student/exam_result.html', attempt=attempt, questions=questions)

@app.route('/student/certificate')
@role_required('student')
def student_certificate():
    student = get_current_user()
    sc = StudentClass.query.filter_by(student_id=student.id).first()
    cls = sc.cls if sc else None
    level = cls.robotics_level if cls else None
    total_exp = Experiment.query.filter_by(level=level).count() if level else 0
    approved  = StudentProgress.query.filter_by(student_id=student.id, status='approved').count()
    eligible  = total_exp > 0 and approved >= total_exp
    passed_exams = ExamAttempt.query.filter_by(student_id=student.id, passed=True).count()
    return render_template('student/certificate.html', cls=cls, level=level,
                           eligible=eligible, approved=approved,
                           total_exp=total_exp, passed_exams=passed_exams)

@app.route('/uploads/<path:filename>')
@login_required
def serve_upload(filename):
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)

# ═══════════════════════ SEED ══════════════════════════════════

def init_db():
    with app.app_context():
        db.create_all()
        if User.query.filter_by(role='superadmin').first(): return

        setting = SiteSetting(show_demo_buttons=True)
        db.session.add(setting)

        sa = User(username='superadmin', email='superadmin@motionrobotics.in',
                  role='superadmin', full_name='Super Administrator', avatar_color='#7C3AED')
        sa.set_password('super123'); db.session.add(sa)

        inst = Institute(name='Cambridge International School', code='CIS',
                         address='Pune, Maharashtra', phone='9876543210',
                         email='admin@cis.edu', is_active=True)
        inst.allowed_levels = ROBOTICS_LEVELS
        db.session.add(inst); db.session.flush()

        admin = User(username='admin', email='admin@motionrobotics.in',
                     role='admin', full_name='CIS Administrator',
                     avatar_color='#4F46E5', institute_id=inst.id)
        admin.set_password('admin123'); db.session.add(admin)

        teacher = User(username='teacher1', email='teacher@motionrobotics.in',
                       role='teacher', full_name='Ms. Sanika Sharma',
                       phone='9255452350', avatar_color='#0EA5E9', institute_id=inst.id)
        teacher.set_password('teacher123'); db.session.add(teacher)

        student = User(username='student1', email='student@motionrobotics.in',
                       role='student', full_name='Johe Kumar',
                       roll_number='CIS001', avatar_color='#F59E0B', institute_id=inst.id)
        student.set_password('student123'); db.session.add(student)
        db.session.flush()

        cls = Class(name='Grade 3A', institute_id=inst.id, robotics_level='Level 2: Electronics')
        db.session.add(cls); db.session.flush()
        db.session.add(TeacherClass(teacher_id=teacher.id, class_id=cls.id))
        db.session.add(StudentClass(student_id=student.id, class_id=cls.id))

        sample_exps = [
            ('Introduction to Electronics','Learn basic electronics',1),
            ('Building a Simple Circuit','Build your first LED circuit',2),
            ('LED Blink with Arduino','Program Arduino to blink an LED',3),
            ('Reading a Sensor','Interface a temperature sensor',4),
            ('Connecting Two LEDs in Series','Build a series LED circuit',5),
            ('Switching ON/OFF Buzzer','Control a buzzer with a switch',6),
            ('Explore Magnetic Reed Switch','Magnetic reed switch circuit',7),
            ('Connecting Resistor in Circuit','Add resistors to circuits',8),
            ('Connecting LDR in Circuit','Light-sensing circuit',9),
        ]
        exps = []
        for title, desc, num in sample_exps:
            e = Experiment(title=title, description=desc, level='Level 2: Electronics', exp_number=num)
            db.session.add(e); exps.append(e)
        db.session.flush()
        for e in exps[:6]:
            db.session.add(ExperimentUnlock(experiment_id=e.id, class_id=cls.id, teacher_id=teacher.id))

        for lvl in ROBOTICS_LEVELS:
            ex = Exam(title=f'{lvl.split(": ")[1]} Final Assessment', level=lvl, status='draft')
            db.session.add(ex)

        b = DigitalBook(title='Electronics Fundamentals', level='Level 2: Electronics',
                        description='Complete guide to electronics', cover_emoji='📘')
        db.session.add(b)
        db.session.commit()
        print('✅ DB seeded with Super Admin + CIS Institute')

if __name__ == '__main__':
    init_db()
    app.run(debug=True, port=5000)

@app.route('/superadmin/certificates/<int:sid>')
@role_required('superadmin')
def sa_issue_cert(sid):
    student = User.query.get_or_404(sid)
    sc = StudentClass.query.filter_by(student_id=sid).first()
    cls = sc.cls if sc else None
    level = cls.robotics_level if cls else None
    total_exp = Experiment.query.filter_by(level=level).count() if level else 0
    approved  = StudentProgress.query.filter_by(student_id=sid, status='approved').count()
    passed_exams = ExamAttempt.query.filter_by(student_id=sid, passed=True).count()
    return render_template('superadmin/issue_cert.html', student=student, cls=cls,
                           level=level, total_exp=total_exp, approved=approved, passed_exams=passed_exams)
