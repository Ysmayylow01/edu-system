from flask import Blueprint, render_template, redirect, url_for, request, flash
from models.user import Quiz, QuizLink, QuizResult, Question
from extensions import db
import json, random

student_bp = Blueprint('student', __name__)


def _build_question_list(quiz, questions_all, qtype_filter, question_count, shuffle_q, shuffle_o):
    """Apply type filter, shuffle and count limits.
    Returns (questions, orders_json, effective_points).
    effective_points distributes 100 total points evenly across the selected questions.
    """
    if qtype_filter == 'mcq':
        questions = [q for q in questions_all if q.question_type == 'mcq']
    elif qtype_filter == 'open':
        questions = [q for q in questions_all if q.question_type == 'open']
    else:
        questions = list(questions_all)

    if shuffle_q:
        random.shuffle(questions)

    if question_count and question_count > 0:
        questions = questions[:question_count]

    orders = {}
    for q in questions:
        if q.question_type == 'mcq':
            opts = ['A', 'B', 'C', 'D']
            if shuffle_o:
                random.shuffle(opts)
            orders[str(q.id)] = opts

    # Distribute 100 points evenly; first (100 % n) questions get base+1
    n = len(questions)
    effective_points = {}
    if n > 0:
        base = 100 // n
        remainder = 100 % n
        for i, q in enumerate(questions):
            effective_points[str(q.id)] = base + (1 if i < remainder else 0)

    return questions, json.dumps(orders), effective_points


def _score_and_save(quiz, questions, student_name, student_id_num, time_taken,
                    orders_json, effective_points):
    try:
        orders = json.loads(orders_json)
    except Exception:
        orders = {}

    answers = {}
    score = 0
    has_open = False

    for q in questions:
        q_str = str(q.id)
        eff_pts = effective_points.get(q_str, q.points)
        if q.question_type == 'mcq':
            selected_pos = request.form.get(f'q_{q.id}', '')
            q_order = orders.get(q_str, ['A', 'B', 'C', 'D'])
            pos_map = {'A': 0, 'B': 1, 'C': 2, 'D': 3}
            original_opt = q_order[pos_map[selected_pos]] if selected_pos in pos_map else ''
            answers[q_str] = {
                'type': 'mcq', 'selected_pos': selected_pos, 'original': original_opt,
                'effective_points': eff_pts
            }
            if original_opt == q.correct_answer:
                score += eff_pts
        else:
            text_answer = request.form.get(f'open_{q.id}', '').strip()
            answers[q_str] = {
                'type': 'open', 'text_answer': text_answer,
                'teacher_grade': None, 'teacher_feedback': '',
                'effective_points': eff_pts
            }
            has_open = True

    total_points = sum(effective_points.get(str(q.id), q.points) for q in questions)
    percentage = round(score / total_points * 100, 1) if total_points > 0 else 0

    result = QuizResult(
        quiz_id=quiz.id,
        student_name=student_name,
        student_id_num=student_id_num,
        score=score,
        total_points=total_points,
        percentage=percentage,
        answers=json.dumps(answers),
        time_taken=time_taken,
        is_graded=not has_open
    )
    db.session.add(result)
    db.session.commit()
    return result


# ── Default quiz link ─────────────────────────────────────────────────────────

@student_bp.route('/<token>', methods=['GET', 'POST'])
def take_quiz(token):
    quiz = Quiz.query.filter_by(access_token=token, is_active=True).first_or_404()
    all_questions = Question.query.filter_by(quiz_id=quiz.id).order_by(Question.order_num).all()

    if not all_questions:
        return render_template('student/no_questions.html', quiz=quiz)

    cfg = {
        'qtype_filter': 'all',
        'question_count': quiz.question_count or 0,
        'shuffle_q': quiz.shuffle_questions,
        'shuffle_o': quiz.shuffle_options,
    }
    return _handle_quiz_request(quiz, all_questions, cfg)


# ── Custom QuizLink ───────────────────────────────────────────────────────────

@student_bp.route('/l/<link_token>', methods=['GET', 'POST'])
def take_quiz_link(link_token):
    link = QuizLink.query.filter_by(token=link_token, is_active=True).first_or_404()
    quiz = Quiz.query.filter_by(id=link.quiz_id, is_active=True).first_or_404()
    all_questions = Question.query.filter_by(quiz_id=quiz.id).order_by(Question.order_num).all()

    if not all_questions:
        return render_template('student/no_questions.html', quiz=quiz)

    cfg = {
        'qtype_filter': link.question_type_filter,
        'question_count': link.question_count or 0,
        'shuffle_q': link.shuffle_questions,
        'shuffle_o': link.shuffle_options,
    }
    return _handle_quiz_request(quiz, all_questions, cfg)


def _handle_quiz_request(quiz, all_questions, cfg):
    if request.method == 'GET':
        questions, orders_json, effective_points = _build_question_list(
            quiz, all_questions,
            cfg['qtype_filter'], cfg['question_count'],
            cfg['shuffle_q'], cfg['shuffle_o']
        )
        if not questions:
            return render_template('student/no_questions.html', quiz=quiz)
        return render_template('student/quiz.html',
            quiz=quiz, questions=questions, orders_json=orders_json,
            effective_points=effective_points,
            effective_points_json=json.dumps(effective_points))

    # POST
    student_name = request.form.get('student_name', '').strip()
    student_id_num = request.form.get('student_id', '').strip()
    time_taken = int(request.form.get('time_taken', 0))
    orders_json = request.form.get('orders_json', '{}')
    effective_points_json = request.form.get('effective_points_json', '{}')

    try:
        orders = json.loads(orders_json)
        effective_points = json.loads(effective_points_json)
    except Exception:
        orders = {}
        effective_points = {}

    # Reconstruct which questions were in this attempt
    submitted_ids = set()
    for k in request.form.keys():
        if k.startswith('q_') or k.startswith('open_'):
            try:
                submitted_ids.add(int(k.split('_', 1)[1]))
            except ValueError:
                pass
    for k in orders.keys():
        try:
            submitted_ids.add(int(k))
        except ValueError:
            pass

    if not submitted_ids:
        questions, _, effective_points = _build_question_list(
            quiz, all_questions,
            cfg['qtype_filter'], cfg['question_count'],
            cfg['shuffle_q'], cfg['shuffle_o']
        )
    else:
        id_to_q = {q.id: q for q in all_questions}
        questions = [id_to_q[i] for i in submitted_ids if i in id_to_q]

    if not student_name:
        flash('Adyňyzy girizmek hökman!', 'error')
        questions2, orders_json2, eff2 = _build_question_list(
            quiz, all_questions,
            cfg['qtype_filter'], cfg['question_count'],
            cfg['shuffle_q'], cfg['shuffle_o']
        )
        return render_template('student/quiz.html',
            quiz=quiz, questions=questions2, orders_json=orders_json2,
            effective_points=eff2,
            effective_points_json=json.dumps(eff2))

    result = _score_and_save(
        quiz, questions, student_name, student_id_num, time_taken,
        orders_json, effective_points
    )
    return redirect(url_for('student.quiz_done', result_id=result.id))


# ── Result ────────────────────────────────────────────────────────────────────

@student_bp.route('/result/<int:result_id>')
def quiz_done(result_id):
    result = QuizResult.query.get_or_404(result_id)
    quiz = result.quiz
    answers = json.loads(result.answers) if result.answers else {}
    q_ids = {int(k) for k in answers.keys()}
    questions = Question.query.filter(
        Question.quiz_id == quiz.id,
        Question.id.in_(q_ids)
    ).order_by(Question.order_num).all()
    return render_template('student/result.html',
        result=result, quiz=quiz, questions=questions, answers=answers)
