from flask import Blueprint, render_template, redirect, url_for, request, flash, jsonify, abort
from flask_login import login_required, current_user
from functools import wraps
from extensions import db
from models.user import Topic, Quiz, Question, QuizResult, QuizLink
from utils.ai_helper import generate_quiz_with_ai, generate_quiz_from_content, analyze_quiz_results, extract_text_from_file
import json

teacher_bp = Blueprint('teacher', __name__)

def teacher_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not current_user.is_authenticated or current_user.role not in ('teacher', 'superadmin'):
            return redirect(url_for('auth.login'))
        return f(*args, **kwargs)
    return decorated

def owns_quiz(quiz):
    if current_user.role == 'superadmin':
        return True
    return quiz.teacher_id == current_user.id

# ── Dashboard ─────────────────────────────────────────────────────────────────

@teacher_bp.route('/dashboard')
@login_required
@teacher_required
def dashboard():
    search = request.args.get('q', '').strip()
    topic_filter = request.args.get('topic_id', '')
    status_filter = request.args.get('status', '')

    if current_user.role == 'superadmin':
        topics = Topic.query.all()
        quiz_q = Quiz.query
    else:
        topics = Topic.query.filter_by(teacher_id=current_user.id).all()
        quiz_q = Quiz.query.filter_by(teacher_id=current_user.id)

    if search:
        quiz_q = quiz_q.filter(Quiz.title.ilike(f'%{search}%'))
    if topic_filter:
        quiz_q = quiz_q.filter_by(topic_id=int(topic_filter))
    if status_filter == 'active':
        quiz_q = quiz_q.filter_by(is_active=True)
    elif status_filter == 'inactive':
        quiz_q = quiz_q.filter_by(is_active=False)

    quizzes = quiz_q.order_by(Quiz.created_at.desc()).all()

    if current_user.role == 'superadmin':
        total_results = QuizResult.query.count()
        ungraded = QuizResult.query.filter_by(is_graded=False).count()
    else:
        total_results = QuizResult.query.join(Quiz).filter(Quiz.teacher_id == current_user.id).count()
        ungraded = QuizResult.query.join(Quiz).filter(
            Quiz.teacher_id == current_user.id,
            QuizResult.is_graded == False
        ).count()

    stats = {
        'topics': len(topics),
        'quizzes': len(quizzes),
        'results': total_results,
        'ungraded': ungraded
    }
    return render_template('teacher/dashboard.html',
        topics=topics, quizzes=quizzes, stats=stats,
        search=search, topic_filter=topic_filter, status_filter=status_filter)

# ── Topics ────────────────────────────────────────────────────────────────────

@teacher_bp.route('/topics/create', methods=['GET', 'POST'])
@login_required
@teacher_required
def create_topic():
    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        description = request.form.get('description', '').strip()
        if not title:
            flash('Tema ady gerek!', 'error')
            return render_template('teacher/create_topic.html')
        topic = Topic(title=title, description=description, teacher_id=current_user.id)
        db.session.add(topic)
        db.session.commit()
        flash(f'Tema "{title}" döredildi!', 'success')
        return redirect(url_for('teacher.dashboard'))
    return render_template('teacher/create_topic.html')

@teacher_bp.route('/topics/<int:topic_id>/delete', methods=['POST'])
@login_required
@teacher_required
def delete_topic(topic_id):
    topic = Topic.query.get_or_404(topic_id)
    if topic.teacher_id != current_user.id and current_user.role != 'superadmin':
        abort(403)
    db.session.delete(topic)
    db.session.commit()
    flash('Tema pozuldy.', 'success')
    return redirect(url_for('teacher.dashboard'))

# ── Quiz CRUD ─────────────────────────────────────────────────────────────────

@teacher_bp.route('/quizzes/create', methods=['GET', 'POST'])
@login_required
@teacher_required
def create_quiz():
    if current_user.role == 'superadmin':
        topics = Topic.query.all()
    else:
        topics = Topic.query.filter_by(teacher_id=current_user.id).all()

    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        topic_id = request.form.get('topic_id')
        time_limit = int(request.form.get('time_limit', 30))
        question_count = int(request.form.get('question_count', 0))
        shuffle_questions = 'shuffle_questions' in request.form
        shuffle_options = 'shuffle_options' in request.form

        if not title or not topic_id:
            flash('Ähli meýdanlary dolduryň!', 'error')
            return render_template('teacher/create_quiz.html', topics=topics)

        topic = Topic.query.get_or_404(topic_id)
        if topic.teacher_id != current_user.id and current_user.role != 'superadmin':
            abort(403)

        quiz = Quiz(
            title=title, topic_id=topic_id, teacher_id=current_user.id,
            time_limit=time_limit, question_count=question_count,
            shuffle_questions=shuffle_questions, shuffle_options=shuffle_options
        )
        db.session.add(quiz)
        db.session.commit()
        flash('Quiz döredildi! Indi soraglar goşuň.', 'success')
        return redirect(url_for('teacher.add_questions', quiz_id=quiz.id))

    return render_template('teacher/create_quiz.html', topics=topics)

@teacher_bp.route('/quizzes/<int:quiz_id>/edit', methods=['GET', 'POST'])
@login_required
@teacher_required
def edit_quiz(quiz_id):
    quiz = Quiz.query.get_or_404(quiz_id)
    if not owns_quiz(quiz):
        abort(403)

    if current_user.role == 'superadmin':
        topics = Topic.query.all()
    else:
        topics = Topic.query.filter_by(teacher_id=current_user.id).all()

    if request.method == 'POST':
        quiz.title = request.form.get('title', '').strip()
        quiz.topic_id = request.form.get('topic_id')
        quiz.time_limit = int(request.form.get('time_limit', 30))
        quiz.question_count = int(request.form.get('question_count', 0))
        quiz.shuffle_questions = 'shuffle_questions' in request.form
        quiz.shuffle_options = 'shuffle_options' in request.form
        db.session.commit()
        flash('Quiz üýtgedildi!', 'success')
        return redirect(url_for('teacher.add_questions', quiz_id=quiz.id))

    return render_template('teacher/edit_quiz.html', quiz=quiz, topics=topics)

@teacher_bp.route('/quizzes/<int:quiz_id>/delete', methods=['POST'])
@login_required
@teacher_required
def delete_quiz(quiz_id):
    quiz = Quiz.query.get_or_404(quiz_id)
    if not owns_quiz(quiz):
        abort(403)
    db.session.delete(quiz)
    db.session.commit()
    flash('Quiz pozuldy.', 'success')
    return redirect(url_for('teacher.dashboard'))

@teacher_bp.route('/quizzes/<int:quiz_id>/toggle', methods=['POST'])
@login_required
@teacher_required
def toggle_quiz(quiz_id):
    quiz = Quiz.query.get_or_404(quiz_id)
    if not owns_quiz(quiz):
        abort(403)
    quiz.is_active = not quiz.is_active
    db.session.commit()
    return jsonify({'active': quiz.is_active})

# ── Questions ─────────────────────────────────────────────────────────────────

@teacher_bp.route('/quizzes/<int:quiz_id>/questions', methods=['GET', 'POST'])
@login_required
@teacher_required
def add_questions(quiz_id):
    quiz = Quiz.query.get_or_404(quiz_id)
    if not owns_quiz(quiz):
        abort(403)

    if request.method == 'POST':
        action = request.form.get('action')

        if action == 'add_question':
            q = Question(
                quiz_id=quiz.id,
                question_type='mcq',
                text=request.form.get('text', '').strip(),
                option_a=request.form.get('option_a', '').strip(),
                option_b=request.form.get('option_b', '').strip(),
                option_c=request.form.get('option_c', '').strip(),
                option_d=request.form.get('option_d', '').strip(),
                correct_answer=request.form.get('correct_answer', 'A'),
                points=int(request.form.get('points', 1)),
                order_num=len(quiz.questions)
            )
            db.session.add(q)
            db.session.commit()
            flash('Sorag goşuldy!', 'success')

        elif action == 'add_open_question':
            text = request.form.get('open_text', '').strip()
            points = int(request.form.get('open_points', 5))
            if not text:
                flash('Sorag teksti gerek!', 'error')
            else:
                q = Question(
                    quiz_id=quiz.id, question_type='open',
                    text=text, points=points, order_num=len(quiz.questions)
                )
                db.session.add(q)
                db.session.commit()
                flash('Açyk sorag goşuldy!', 'success')

        elif action == 'delete_question':
            q_id = request.form.get('question_id')
            q = Question.query.get(q_id)
            if q and q.quiz_id == quiz.id:
                db.session.delete(q)
                db.session.commit()
                flash('Sorag pozuldy.', 'success')

        return redirect(url_for('teacher.add_questions', quiz_id=quiz_id))

    return render_template('teacher/add_questions.html', quiz=quiz)

@teacher_bp.route('/quizzes/<int:quiz_id>/questions/<int:q_id>/edit', methods=['GET', 'POST'])
@login_required
@teacher_required
def edit_question(quiz_id, q_id):
    quiz = Quiz.query.get_or_404(quiz_id)
    if not owns_quiz(quiz):
        abort(403)
    q = Question.query.get_or_404(q_id)
    if q.quiz_id != quiz.id:
        abort(404)

    if request.method == 'POST':
        q.text = request.form.get('text', '').strip()
        if q.question_type == 'mcq':
            q.option_a = request.form.get('option_a', '').strip()
            q.option_b = request.form.get('option_b', '').strip()
            q.option_c = request.form.get('option_c', '').strip()
            q.option_d = request.form.get('option_d', '').strip()
            q.correct_answer = request.form.get('correct_answer', 'A')
        q.points = int(request.form.get('points', 1))
        db.session.commit()
        flash('Sorag üýtgedildi!', 'success')
        return redirect(url_for('teacher.add_questions', quiz_id=quiz.id))

    return render_template('teacher/edit_question.html', quiz=quiz, question=q)

# ── AI generation ─────────────────────────────────────────────────────────────

@teacher_bp.route('/quizzes/<int:quiz_id>/ai-generate', methods=['POST'])
@login_required
@teacher_required
def ai_generate(quiz_id):
    quiz = Quiz.query.get_or_404(quiz_id)
    if not owns_quiz(quiz):
        abort(403)
    data = request.get_json()
    questions = generate_quiz_with_ai(
        data.get('topic', quiz.topic.title),
        int(data.get('num_questions', 5)),
        data.get('difficulty', 'medium'),
        data.get('language', 'turkmen')
    )
    if not questions:
        return jsonify({'success': False, 'error': 'AI sorag döredip bilmedi. API açaryny barlaň.'})
    _save_ai_questions(quiz, questions)
    return jsonify({'success': True, 'added': len(questions)})

@teacher_bp.route('/quizzes/<int:quiz_id>/ai-generate-from-file', methods=['POST'])
@login_required
@teacher_required
def ai_generate_from_file(quiz_id):
    quiz = Quiz.query.get_or_404(quiz_id)
    if not owns_quiz(quiz):
        abort(403)

    content_text = ''
    uploaded_file = request.files.get('content_file')
    if uploaded_file and uploaded_file.filename:
        content_text = extract_text_from_file(uploaded_file)
        if not content_text:
            return jsonify({'success': False, 'error': 'Faýldan tekst çykyp bolmady.'})
    else:
        content_text = request.form.get('content_text', '').strip()

    if not content_text:
        return jsonify({'success': False, 'error': 'Tekst ýa-da faýl gerek!'})

    questions = generate_quiz_from_content(
        content_text,
        int(request.form.get('num_questions', 5)),
        request.form.get('difficulty', 'medium'),
        request.form.get('language', 'turkmen')
    )
    if not questions:
        return jsonify({'success': False, 'error': 'AI sorag döredip bilmedi. API açaryny barlaň.'})
    _save_ai_questions(quiz, questions)
    return jsonify({'success': True, 'added': len(questions)})

def _save_ai_questions(quiz, questions):
    offset = len(quiz.questions)
    for i, q_data in enumerate(questions):
        q = Question(
            quiz_id=quiz.id, question_type='mcq',
            text=q_data.get('text', ''),
            option_a=q_data.get('option_a', ''),
            option_b=q_data.get('option_b', ''),
            option_c=q_data.get('option_c', ''),
            option_d=q_data.get('option_d', ''),
            correct_answer=q_data.get('correct_answer', 'A').upper(),
            points=q_data.get('points', 1),
            order_num=offset + i
        )
        db.session.add(q)
    db.session.commit()

# ── Quiz Links ────────────────────────────────────────────────────────────────

@teacher_bp.route('/quizzes/<int:quiz_id>/links', methods=['GET', 'POST'])
@login_required
@teacher_required
def manage_links(quiz_id):
    quiz = Quiz.query.get_or_404(quiz_id)
    if not owns_quiz(quiz):
        abort(403)

    if request.method == 'POST':
        label = request.form.get('label', '').strip()
        q_type = request.form.get('question_type_filter', 'all')
        q_count = int(request.form.get('question_count', 0))
        shuffle_q = 'shuffle_questions' in request.form
        shuffle_o = 'shuffle_options' in request.form

        link = QuizLink(
            quiz_id=quiz.id,
            label=label,
            question_type_filter=q_type,
            question_count=q_count,
            shuffle_questions=shuffle_q,
            shuffle_options=shuffle_o
        )
        db.session.add(link)
        db.session.commit()
        flash('Täze link döredildi!', 'success')
        return redirect(url_for('teacher.manage_links', quiz_id=quiz_id))

    links = QuizLink.query.filter_by(quiz_id=quiz_id).order_by(QuizLink.created_at.desc()).all()
    mcq_count = sum(1 for q in quiz.questions if q.question_type == 'mcq')
    open_count = sum(1 for q in quiz.questions if q.question_type == 'open')
    return render_template('teacher/manage_links.html',
        quiz=quiz, links=links, mcq_count=mcq_count, open_count=open_count)

@teacher_bp.route('/links/<int:link_id>/delete', methods=['POST'])
@login_required
@teacher_required
def delete_link(link_id):
    link = QuizLink.query.get_or_404(link_id)
    quiz = Quiz.query.get_or_404(link.quiz_id)
    if not owns_quiz(quiz):
        abort(403)
    db.session.delete(link)
    db.session.commit()
    flash('Link pozuldy.', 'success')
    return redirect(url_for('teacher.manage_links', quiz_id=link.quiz_id))

@teacher_bp.route('/links/<int:link_id>/toggle', methods=['POST'])
@login_required
@teacher_required
def toggle_link(link_id):
    link = QuizLink.query.get_or_404(link_id)
    quiz = Quiz.query.get_or_404(link.quiz_id)
    if not owns_quiz(quiz):
        abort(403)
    link.is_active = not link.is_active
    db.session.commit()
    return jsonify({'active': link.is_active})

# ── Results ───────────────────────────────────────────────────────────────────

@teacher_bp.route('/quizzes/<int:quiz_id>/results')
@login_required
@teacher_required
def quiz_results(quiz_id):
    quiz = Quiz.query.get_or_404(quiz_id)
    if not owns_quiz(quiz):
        abort(403)

    search = request.args.get('q', '').strip()
    sort = request.args.get('sort', 'date')
    graded_filter = request.args.get('graded', '')

    res_q = QuizResult.query.filter_by(quiz_id=quiz_id)
    if search:
        res_q = res_q.filter(
            (QuizResult.student_name.ilike(f'%{search}%')) |
            (QuizResult.student_id_num.ilike(f'%{search}%'))
        )
    if graded_filter == 'pending':
        res_q = res_q.filter_by(is_graded=False)
    elif graded_filter == 'done':
        res_q = res_q.filter_by(is_graded=True)

    if sort == 'score_desc':
        res_q = res_q.order_by(QuizResult.percentage.desc())
    elif sort == 'score_asc':
        res_q = res_q.order_by(QuizResult.percentage.asc())
    else:
        res_q = res_q.order_by(QuizResult.submitted_at.desc())

    results = res_q.all()
    analysis = ''
    if results:
        analysis = analyze_quiz_results(quiz.title, [{'percentage': r.percentage} for r in results])

    ungraded_count = sum(1 for r in results if not r.is_graded)
    return render_template('teacher/quiz_results.html',
        quiz=quiz, results=results, analysis=analysis,
        search=search, sort=sort, graded_filter=graded_filter,
        ungraded_count=ungraded_count)

@teacher_bp.route('/quizzes/<int:quiz_id>/results/<int:result_id>')
@login_required
@teacher_required
def result_detail(quiz_id, result_id):
    quiz = Quiz.query.get_or_404(quiz_id)
    if not owns_quiz(quiz):
        abort(403)
    result = QuizResult.query.get_or_404(result_id)
    answers = json.loads(result.answers) if result.answers else {}
    return render_template('teacher/result_detail.html', quiz=quiz, result=result, answers=answers)

@teacher_bp.route('/quizzes/<int:quiz_id>/results/<int:result_id>/grade', methods=['POST'])
@login_required
@teacher_required
def grade_open_answers(quiz_id, result_id):
    quiz = Quiz.query.get_or_404(quiz_id)
    if not owns_quiz(quiz):
        abort(403)
    result = QuizResult.query.get_or_404(result_id)
    answers = json.loads(result.answers) if result.answers else {}

    open_questions = [q for q in quiz.questions if q.question_type == 'open']
    for q in open_questions:
        q_str = str(q.id)
        if f'grade_{q.id}' in request.form and q_str in answers:
            eff_pts = answers[q_str].get('effective_points', q.points)
            grade = max(0, min(int(request.form.get(f'grade_{q.id}', 0)), eff_pts))
            feedback = request.form.get(f'feedback_{q.id}', '').strip()
            answers[q_str]['teacher_grade'] = grade
            answers[q_str]['teacher_feedback'] = feedback

    total_score = 0
    total_points = 0
    for q in quiz.questions:
        q_str = str(q.id)
        ans = answers.get(q_str)
        if ans is None:
            continue
        eff_pts = ans.get('effective_points', q.points)
        total_points += eff_pts
        if q.question_type == 'mcq':
            if ans.get('original', '') == q.correct_answer:
                total_score += eff_pts
        else:
            total_score += ans.get('teacher_grade') or 0

    result.score = total_score
    result.total_points = total_points
    result.percentage = round(total_score / total_points * 100, 1) if total_points > 0 else 0
    result.answers = json.dumps(answers)
    result.is_graded = True
    db.session.commit()

    flash('Bahalar ýadda saklandy!', 'success')
    return redirect(url_for('teacher.result_detail', quiz_id=quiz_id, result_id=result_id))

# ── Settings ──────────────────────────────────────────────────────────────────

@teacher_bp.route('/settings', methods=['GET', 'POST'])
@login_required
@teacher_required
def settings():
    from flask import current_app
    if request.method == 'POST':
        api_key = request.form.get('api_key', '').strip()
        current_app.config['OPENROUTER_API_KEY'] = api_key
        flash('API açary ýadda saklandy!', 'success')
    return render_template('teacher/settings.html')
