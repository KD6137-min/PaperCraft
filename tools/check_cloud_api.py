"""Verify deployed HTTPS API, generated PDF, and rejection of invalid requests."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import re
from pathlib import Path
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import fitz


def verify(base, output):
    base = base.rstrip('/') + '/'
    output.mkdir(parents=True, exist_ok=True)
    report = {'url': base, 'ok': False, 'checks': []}
    def request(path, payload=None, headers=None):
        data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode('utf-8')
        return urlopen(Request(base + path, data=data, headers={
            'Content-Type': 'application/json', **(headers or {})}), timeout=90)
    try:
        with request('health') as response:
            assert json.load(response) == {'status': 'ok'}
        with request('') as response:
            html = response.read().decode('utf-8')
            assert '答题卡生成器' in html
            entry = re.search(r'src="(\./(?:assets/[a-f0-9]{24}/)?app\.js)"', html)
            assert entry, 'Missing editor entry module'
        with request(entry.group(1)[2:]) as response:
            assert 'javascript' in response.headers['Content-Type']
            assert response.read()
        with request('api-path.js') as response:
            assert 'javascript' in response.headers['Content-Type']
        with request('api/default') as response:
            assert response.headers['Cache-Control'] == 'no-store'
            project = json.load(response)['project']
        assert [q['kind'] for q in project['subjective_questions']] == ['fill'] * 5 + ['short'] * 4
        report['checks'].append('https-default-and-subdirectory-assets')
        project['course_name'] = '云端验收课程'
        started = time.monotonic()
        with request('api/render', project) as response:
            rendered = json.load(response)
        assert len(rendered['pages']) == 3
        assert rendered['project']['course_name'] == project['course_name']
        assert all(page['image'].startswith('data:image/svg+xml;base64,') for page in rendered['pages'])
        report['render_seconds'] = round(time.monotonic() - started, 2)
        report['checks'].append('three-page-svg-preview')
        with request('api/pdf', project, {'X-Allow-Warnings': '1'}) as response:
            pdf = response.read()
            assert response.headers['Content-Type'] == 'application/pdf'
        (output / 'cloud-acceptance.pdf').write_bytes(pdf)
        with fitz.open(stream=pdf, filetype='pdf') as doc:
            assert len(doc) == 3
            text = ''.join(page.get_text() for page in doc)
            assert '云端验收课程' in text and '1-20' in text
            assert abs(doc[0].rect.width - 364 * 72 / 25.4) < 1
            assert abs(doc[0].rect.height - 257 * 72 / 25.4) < 1
            report['pdf_fonts'] = sorted({font[3] for page in doc for font in page.get_fonts()})
            doc[0].get_pixmap(matrix=fitz.Matrix(1.2, 1.2)).save(output / 'cloud-pdf-page1.png')
        report['checks'].append('pdf-text-fonts-and-physical-size')
        for path, payload, expected in [('api/render', [], 400), ('api/docx', {}, 404)]:
            try:
                request(path, payload)
                raise AssertionError('Invalid request was accepted')
            except HTTPError as exc:
                assert exc.code == expected, (path, exc.code)
                exc.close()
        try:
            urlopen(Request(base + 'api/render', data=b'', headers={'Content-Length': str(16*1024*1024+1)}), timeout=10)
            raise AssertionError('Oversize request was accepted')
        except HTTPError as exc:
            assert exc.code == 413
            exc.close()
        report['checks'].append('invalid-payload-word-disabled-and-size-limit')
        time.sleep(3)
        def burst(_):
            try:
                with request('api/default') as response:
                    response.read()
                    return response.status
            except HTTPError as exc:
                code = exc.code
                exc.close()
                return code
        with ThreadPoolExecutor(max_workers=8) as pool:
            codes = list(pool.map(burst, range(24)))
        assert 200 in codes and 429 in codes and set(codes) <= {200, 429}, codes
        report['checks'].append('gateway-rate-or-connection-limit')
        report['ok'] = True
        return report
    finally:
        (output / 'results.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('url')
    parser.add_argument('--output', type=Path, default=Path('build/cloud-api-smoke'))
    args = parser.parse_args()
    print(json.dumps(verify(args.url, args.output), ensure_ascii=False, indent=2))
