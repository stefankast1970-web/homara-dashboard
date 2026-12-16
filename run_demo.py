"""Run a loopback-only demo with generated fictional data and no external integrations."""
import argparse
import json
import os
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def create_demo(data_dir=None):
    runtime = Path(data_dir or (ROOT / 'data' / 'demo')).resolve()
    runtime.mkdir(parents=True, exist_ok=True)
    marker = runtime / '.homara-demo'
    if not marker.exists() and any(runtime.iterdir()):
        raise RuntimeError('Choose an empty directory: existing data without a demo marker will not be used.')
    marker.write_text('fictional-demo-v1\n', encoding='utf-8')
    demo_config = json.loads((ROOT / 'config.example.json').read_text(encoding='utf-8'))
    (runtime / 'config.json').write_text(json.dumps(demo_config, indent=2), encoding='utf-8')
    # Set every runtime path before importing app, including environment overrides from a user's shell.
    os.environ['HOMARA_DATA_DIR'] = str(runtime)
    os.environ['HOMARA_DB_FILE'] = str(runtime / 'homara.sqlite3')
    os.environ['HOMARA_NOTE_ATTACHMENTS_DIR'] = str(runtime / 'note_attachments')
    os.environ['HOMARA_CONFIG_FILE'] = str(runtime / 'config.json')
    os.environ['HOMARA_LOCAL_DEMO'] = '1'
    os.environ['HOMARA_DISABLE_ACTION_LEDGER'] = '1'
    for key in ('OPENWEATHER_API_KEY', 'HOMARA_TAILSCALE_USERS', 'HOMARA_CAST_HOST', 'OLLAMA_URL', 'SEARXNG_URL'):
        os.environ.pop(key, None)
    import app as homara
    if homara.DATA_DIR != runtime:
        raise RuntimeError('app was already imported with another data directory; start a fresh Python process.')

    fixture = json.loads((ROOT / 'examples' / 'demo-data.json').read_text(encoding='utf-8'))
    seeded = runtime / '.seeded'
    if not seeded.exists():
        for project in fixture['projects']:
            with homara.get_db_conn() as conn:
                exists = conn.execute('SELECT 1 FROM projects WHERE name = ?', (project['name'],)).fetchone()
            if not exists:
                homara.create_project(project)
        today = date.today()
        monday = today - timedelta(days=today.weekday())
        for task in fixture['tasks']:
            with homara.get_db_conn() as conn:
                exists = conn.execute('SELECT 1 FROM todos WHERE text = ?', (task['text'],)).fetchone()
            if not exists:
                homara.create_week_todo({**task, 'week_start': monday.isoformat(), 'day': today.weekday(), 'status': 'open'})
        notebook_id = homara.load_notebooks()[0]['id']
        with homara.get_db_conn() as conn:
            exists = conn.execute('SELECT 1 FROM note_pages WHERE title = ?', (fixture['note']['title'],)).fetchone()
        if not exists:
            homara.create_note_page({**fixture['note'], 'notebook_id': notebook_id})
        now = datetime.now().isoformat(timespec='seconds')
        with homara.get_db_conn() as conn:
            if not conn.execute('SELECT 1 FROM calendar_events WHERE title = ?', ('Fokuszeit – Demo-Garten',)).fetchone():
                homara.insert_calendar_event(conn, {'title': 'Fokuszeit – Demo-Garten', 'type': 'focusblock', 'project': 'Demo-Garten', 'starts_at': today.isoformat()+'T10:00', 'ends_at': today.isoformat()+'T10:30', 'all_day': False, 'repeats': 'none', 'notes': 'Frei erfundener Demotermin.'}, now)
        seeded.write_text('fictional-demo-v1\n', encoding='utf-8')

    weather = {'place': 'Demostadt', 'temp': 19, 'feels_like': 19, 'humidity': 55, 'desc': 'Demo: leicht bewölkt', 'wind': 2, 'icon': '', 'today_periods': [], 'alerts': [], 'tz': 0, 'comfort': None}
    homara.get_weather = lambda: dict(weather)
    homara.llm_impulse = lambda *a, **k: None
    homara.app.view_functions['api_news'] = lambda: homara.jsonify([
        {'title': 'Demo: Ein guter Tag für eine kleine Idee', 'link': '#'},
        {'title': 'Demo: Zeit für eine Pause im Grünen', 'link': '#'}
    ])

    def offline_request(*args, **kwargs):
        raise homara.requests.ConnectionError('External requests are disabled in the fictional demo.')
    homara.requests.sessions.Session.request = offline_request

    @homara.app.after_request
    def label_demo(response):
        if response.mimetype == 'text/html' and not response.direct_passthrough:
            banner = '<div role="note" style="position:fixed;bottom:10px;left:50%;transform:translateX(-50%);z-index:9999;padding:7px 15px;border-radius:20px;background:#1f2937;color:white;font:13px system-ui;box-shadow:0 2px 12px #0003">DEMO · Alle Inhalte sind erfunden · Fictional sample data</div>'
            response.set_data(response.get_data(as_text=True).replace('</body>', banner+'</body>'))
        return response
    return homara


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=5055)
    parser.add_argument('--data-dir', type=Path)
    args = parser.parse_args()
    homara = create_demo(args.data_dir)
    print(f'Fictional demo: http://127.0.0.1:{args.port} — local access only', flush=True)
    homara.app.run(host='127.0.0.1', port=args.port, debug=False, use_reloader=False)


if __name__ == '__main__':
    main()
