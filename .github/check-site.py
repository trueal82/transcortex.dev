#!/usr/bin/env python3
"""Check generated routes, local assets, language pairs and contact options."""
import importlib.util
import json
import re
import sys
import time
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import html5lib

sys.dont_write_bytecode = True
validation_started = time.perf_counter()
ROOT = Path(__file__).resolve().parent.parent
site = ROOT / 'site'
spec = importlib.util.spec_from_file_location('site_builder', ROOT / 'build.py')
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)
logger = builder.configure_logging('transcortex.validation')
messages = json.loads((ROOT / 'pages/contact-messages.json').read_text())
CALENDLY = 'https://calendly.com/alexander-truemper'
SITE = 'https://transcortex.dev'

class Page(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.ids = []
        self.elements = []
        self.jsonld = []
        self._depth = 0
        self._buf = []
        self._articles = []
        self.html_issues = []
        self.feed(text)
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.elements.append((tag, attrs))
        if tag == 'article':
            self._articles.append(False)
        elif tag in ('h1', 'h2', 'h3', 'h4', 'h5', 'h6'):
            self._articles = [True] * len(self._articles)
        if tag in ('ol', 'ul') and attrs.get('role') == 'list':
            self.html_issues.append('redundant list role')
        if 'id' in attrs:
            self.ids.append(attrs['id'])
        if tag == 'script' and attrs.get('type') == 'application/ld+json':
            self._depth += 1
            self._buf = []
    def handle_endtag(self, tag):
        if tag == 'article' and self._articles:
            if not self._articles.pop():
                self.html_issues.append('article lacks a heading')
        if tag == 'script' and self._depth:
            self._depth -= 1
            if self._depth == 0:
                self.jsonld.append(''.join(self._buf))
    def handle_data(self, data):
        if self._depth:
            self._buf.append(data)

errors = []
expected = {site / builder.page_url(slug, lang).lstrip('/') / 'index.html': (slug, lang)
            for slug in builder.PAGES for lang in ('de', 'en')}
actual = set(site.rglob('index.html'))
validation_started = time.perf_counter()
logger.info('Starting HTML validation')
if actual != set(expected):
    errors.append(f'Page set mismatch: missing={set(expected) - actual}, extra={actual - set(expected)}')
parsed = {}
html_files = sorted(site.rglob('*.html'))
source_html_files = sorted(
    path
    for source_root in (ROOT / 'pages', ROOT / 'templates')
    for path in source_root.rglob('*.html')
)

def check_html5(path, text, fragment=False):
    html5_parser = html5lib.HTMLParser(strict=False)
    if fragment:
        html5_parser.parseFragment(text)
    else:
        html5_parser.parse(text)
    for (line, column), code, _ in html5_parser.errors:
        errors.append(
            f'{path.relative_to(ROOT)}: HTML5 parse error at {line}:{column} ({code})'
        )

def report_file_check(path, started):
    elapsed_ms = (time.perf_counter() - started) * 1000
    logger.info('Checked %s in %.1f ms', path.relative_to(ROOT), elapsed_ms)

for path in source_html_files:
    file_started = time.perf_counter()
    text = path.read_text(encoding='utf-8')
    if path == ROOT / 'templates' / 'base.html':
        text = re.sub(r'\{[a-z_]+\}', '', text)
    is_document = path == ROOT / 'templates' / 'base.html' or 'errorpages' in path.parts
    check_html5(path, text, fragment=not is_document)
    for issue in Page(text).html_issues:
        errors.append(f'{path.relative_to(ROOT)}: {issue}')
    report_file_check(path, file_started)

for path in html_files:
    file_started = time.perf_counter()
    text = path.read_text(encoding='utf-8')
    check_html5(path, text)
    if path in actual:
        parsed[path] = Page(text)
    report_file_check(path, file_started)

for path, page in parsed.items():
    slug, lang = expected.get(path, ('', ''))
    def fail(message):
        errors.append(f'{path.relative_to(site)}: {message}')
    for issue in page.html_issues:
        fail(issue)
    if len(page.ids) != len(set(page.ids)):
        fail('duplicate IDs')
    if sum(tag == 'h1' for tag, _ in page.elements) != 1:
        fail('expected exactly one H1')
    if re.search(r'\{[a-z_]+\}', path.read_text()):
        fail('unresolved template placeholder')
    email_count = booking_count = 0
    alternates = {}
    canonical = None
    og = {}
    for tag, attrs in page.elements:
        if tag in ('iframe', 'embed', 'object'):
            fail(f'unexpected active or embedded content: {tag}')
        if tag == 'script' and attrs.get('type') != 'application/ld+json':
            fail('unexpected script tag (only application/ld+json is allowed)')
        if tag == 'img' and 'alt' not in attrs:
            fail('image lacks alt text')
        if tag == 'link' and attrs.get('rel') == 'alternate':
            alternates[attrs.get('hreflang')] = attrs.get('href')
        if tag == 'link' and attrs.get('rel') == 'canonical':
            canonical = attrs.get('href')
        if tag == 'meta' and str(attrs.get('property', '')).startswith('og:'):
            og[attrs['property']] = attrs.get('content')
        for attr in ('href', 'src', 'poster'):
            value = attrs.get(attr)
            if value is None:
                continue
            parts = urlsplit(value)
            if parts.scheme == 'mailto':
                email_count += 1
                q = parse_qs(parts.query)
                if parts.path != 'info@transcortex.dev' or set(q) != {'subject', 'body'}:
                    fail('invalid email recipient or draft fields')
                elif slug and (q['subject'] != [messages[slug][lang]['subject']] or
                               q['body'] != [messages[slug][lang]['body'].replace('\n', '\r\n')]):
                    fail('email draft does not match page and language')
                continue
            if parts.scheme or parts.netloc:
                if value == SITE + builder.page_url(slug, lang):
                    continue
                if tag != 'a' or value != CALENDLY:
                    fail(f'unexpected external URL: {value}')
                elif attrs.get('target') != '_blank' or 'noopener' not in attrs.get('rel', ''):
                    fail('Calendly must open safely in a new tab')
                else:
                    booking_count += 1
                continue
            target = site / parts.path.lstrip('/') if parts.path else path
            if target.is_dir():
                target /= 'index.html'
            if not target.is_file():
                fail(f'broken link or asset: {value}')
            elif parts.fragment and (target not in parsed or parts.fragment not in parsed[target].ids):
                fail(f'broken fragment: {value}')
    if not email_count or not booking_count:
        fail('missing email or Calendly contact option')
    self_url = SITE + builder.page_url(slug, lang)
    if canonical != self_url:
        fail('canonical URL does not match the page own URL')
    title, description = builder.PAGES[slug][2][lang]
    if og.get('og:title') != title or og.get('og:description') != description or og.get('og:url') != self_url:
        fail('Open Graph title, description or URL does not match the page')
    ld_types = set()
    if not page.jsonld:
        fail('missing JSON-LD structured data')
    for block in page.jsonld:
        try:
            data = json.loads(block)
        except ValueError:
            fail('JSON-LD is not valid JSON')
            continue
        for node in data if isinstance(data, list) else [data]:
            if isinstance(node, dict) and node.get('@type'):
                ld_types.add(node['@type'])
            else:
                fail('JSON-LD nodes must be objects with an @type')
    if slug != 'index' and 'BreadcrumbList' not in ld_types:
        fail('subpages need a BreadcrumbList structured data')
    if slug in builder.TRAINING_COURSES and 'Course' not in ld_types:
        fail('training pages need a Course structured data')
    if slug:
        wanted = {l: builder.page_url(slug, l) for l in ('de', 'en')}
        wanted['x-default'] = wanted['de']
        if alternates != wanted:
            fail('incorrect alternate-language links')
robots = (site / 'robots.txt').read_text() if (site / 'robots.txt').is_file() else ''
if 'Allow: /' not in robots or f'Sitemap: {SITE}/sitemap.xml' not in robots:
    errors.append('robots.txt must allow all and declare the sitemap')
sitemap_path = site / 'sitemap.xml'
if not sitemap_path.is_file():
    errors.append('sitemap.xml missing')
else:
    ns = {'sm': 'http://www.sitemaps.org/schemas/sitemap/0.9'}
    urls = ET.parse(sitemap_path).getroot().findall('sm:url', ns)
    locs = {u.find('sm:loc', ns).text for u in urls}
    wanted = {SITE + builder.page_url(slug, lang) for slug in builder.PAGES for lang in ('de', 'en')}
    if locs != wanted:
        errors.append(f'sitemap URL set mismatch: missing={sorted(wanted - locs)}, extra={sorted(locs - wanted)}')
    if any(u.find('sm:lastmod', ns) is None or not u.find('sm:lastmod', ns).text for u in urls):
        errors.append('sitemap entries need a non-empty lastmod')
css = (site / 'assets/css/style.css').read_text()
if '@import' in css or re.search(r'url\([\s\'"]*(?:https?:|//)', css):
    errors.append('Stylesheet includes an external resource')
if errors:
    for error in errors:
        logger.error('%s', error)
    logger.error(
        'HTML validation failed: issues=%d duration_s=%.2f',
        len(errors),
        time.perf_counter() - validation_started,
    )
    sys.exit(1)
logger.info(
    'Completed validation: source_html=%d generated_html=%d duration_s=%.2f',
    len(source_html_files),
    len(html_files),
    time.perf_counter() - validation_started,
)
logger.info(
    'Validation passed: pages=%d; routes, fragments, local assets, language pairs and '
    'email/Calendly links verified',
    len(parsed),
)
