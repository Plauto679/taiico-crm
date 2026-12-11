"""SURA browser download flow. Selector map must be calibrated after authenticated login."""
import json
import os
import re
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from playwright.sync_api import expect
from services.sura_renewals import full_key, shift_months

URL = 'https://portalfuerzaventas.segurossura.com.mx/home'
MONTHS = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre']
REQUIRED_SELECTORS = {'emissions_detail', 'period', 'calendar', 'calendar_previous', 'calendar_next',
                      'calendar_month', 'calendar_day', 'rows', 'policy_link', 'start', 'end',
                      'contractor', 'agent', 'next_page', 'viewer_close'}


def selector_path():
    return Path(os.getenv('SURA_PORTAL_SELECTORS_FILE', str(Path(__file__).with_name('sura_selectors.json'))))


def load_selectors():
    path = selector_path()
    if not path.is_file():
        raise ValueError('Falta validar los controles del portal SURA después del login (.runtime/sura-selectors.json).')
    selectors = json.loads(path.read_text())
    if not REQUIRED_SELECTORS <= selectors.keys() or not all(isinstance(selectors[k], str) and selectors[k] for k in REQUIRED_SELECTORS):
        raise ValueError('Mapa de controles SURA incompleto.')
    return selectors


@contextmanager
def portal(*, headless=True):
    from playwright.sync_api import sync_playwright
    username, password = os.getenv('SURA_PORTAL_USERNAME'), os.getenv('SURA_PORTAL_PASSWORD')
    if not username or not password:
        raise ValueError('Configura SURA_PORTAL_USERNAME y SURA_PORTAL_PASSWORD.')
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel='chrome', headless=headless)
        context = browser.new_context(accept_downloads=True, locale='es-MX')
        page = context.new_page()
        page.set_default_timeout(30000)
        try:
            page.goto(URL, wait_until='domcontentloaded', timeout=60000)
            page.locator('#email').fill(username)
            page.locator('#password').fill(password)
            page.get_by_role('button', name=re.compile(r'Sign in|Iniciar sesi[oó]n', re.I)).click()
            page.wait_for_url(re.compile(r'https://portalfuerzaventas\.segurossura\.com\.mx/home(?:[/?#]|$)'), timeout=90000)
            page.locator('h3:visible').filter(has_text=re.compile(r'^Emisiones$')).wait_for()
            yield page
        finally:
            context.close()
            browser.close()


class SuraPortal:
    def __init__(self, page, selectors):
        self.page, self.s = page, selectors

    def locator(self, name):
        return self.page.locator(self.s[name])

    def select_day(self, target):
        # Calendar navigation is always through arrows, never JS date injection.
        for _ in range(36):
            titles = self.locator('calendar_month').all_inner_texts()
            target_title = MONTHS[target.month - 1]
            for index, title in enumerate(titles):
                if target_title in title.lower() and str(target.year) in title:
                    month = self.locator('calendar_month').nth(index)
                    # calendar_day is relative to calendar_month, which encloses title + grid.
                    cell = month.locator(self.s['calendar_day']).filter(has_text=re.compile(rf'^\s*{target.day}\s*$'))
                    if cell.count() != 1:
                        raise ValueError('Fecha ambigua en el calendario SURA.')
                    cell.click()
                    return
            if not titles:
                raise ValueError('El calendario SURA no muestra meses legibles.')
            first = titles[0].lower()
            month_indexes = [i for i, name in enumerate(MONTHS) if name in first]
            year = re.search(r'\b20\d{2}\b', first)
            if len(month_indexes) != 1 or not year:
                raise ValueError('No se reconoce el mes del calendario SURA.')
            shown = (int(year.group()), month_indexes[0] + 1)
            control = 'calendar_previous' if (target.year, target.month) < shown else 'calendar_next'
            self.locator(control).click()
            expect(self.locator('calendar_month')).not_to_have_text(titles)
        raise ValueError('Se excedió la navegación esperada del calendario.')

    def open_emissions(self, today):
        self.locator('emissions_detail').click()
        self.page.wait_for_url('**/polizas/policyIssuances**')
        # Server-rendered controls can appear before their click handler hydrates.
        for attempt in range(3):
            self.locator('period').click()
            try:
                self.locator('calendar').wait_for(timeout=3000)
                break
            except Exception:
                if attempt == 2:
                    raise
        self.locator('calendar').wait_for()
        self.select_day(shift_months(today, -6))
        self.select_day(shift_months(today, 6))
        self.page.get_by_role('button', name='Aplicar', exact=True).click()
        self.locator('calendar').wait_for(state='hidden')
        text = self.locator('period').inner_text()
        dates = re.findall(r'\d{1,2}/\d{1,2}/\d{4}', text)
        actual = [datetime.strptime(v, '%d/%m/%Y').date() for v in dates]
        if actual != [shift_months(today, -6), shift_months(today, 6)]:
            raise ValueError('SURA no confirmó el periodo de seis meses atrás y adelante.')

    def entries(self):
        seen = set()
        for _ in range(500):
            self.locator('rows').first.wait_for()
            signature = self.locator('rows').all_inner_texts()
            token = tuple(signature)
            if token in seen:
                raise ValueError('La paginación SURA repitió una página.')
            seen.add(token)
            for index in range(self.locator('rows').count()):
                row = self.locator('rows').nth(index)
                def text(name):
                    return row.locator(self.s[name]).inner_text().strip()
                def day(name):
                    match = re.search(r'\d{1,2}/\d{1,2}/\d{4}', text(name))
                    if not match:
                        raise ValueError('Vigencia ilegible en el portal SURA.')
                    return datetime.strptime(match.group(), '%d/%m/%Y').date()
                agent = re.match(r'\s*(\d+)\s*-', text('agent'))
                if not agent:
                    raise ValueError('No se identificó el agente de la póliza.')
                yield {'key': full_key(text('policy_link')), 'start': day('start'), 'end': day('end'),
                       'contractor': text('contractor'), 'agent': agent.group(1), 'row_index': index}
            next_page = self.locator('next_page')
            if next_page.count() == 0 or not next_page.is_enabled() or next_page.get_attribute('aria-disabled') == 'true':
                return
            next_page.click()
            expect(self.locator('rows')).not_to_have_text(signature, timeout=30000)
        raise ValueError('Demasiadas páginas SURA; no se dio por terminada la consulta.')

    def download(self, entry, directory):
        row = self.locator('rows').nth(entry['row_index'])
        if full_key(row.locator(self.s['policy_link']).inner_text()) != entry['key']:
            raise ValueError('La fila cambió antes de descargar la póliza.')
        row.locator(self.s['policy_link']).click()
        try:
            self.page.locator('span:visible').filter(has_text=re.compile(r'^Visualizador de documentos$')).wait_for()
            with self.page.expect_download(timeout=90000) as pending:
                self.page.get_by_text('Descargar', exact=True).click()
            download = pending.value
            if download.failure():
                raise ValueError('SURA no terminó la descarga.')
            path = directory / f"SURA-{entry['key']}-{entry['start']}.pdf"
            download.save_as(path)
            return path.read_bytes()
        finally:
            self.locator('viewer_close').click()
            self.page.locator('span:visible').filter(has_text=re.compile(r'^Visualizador de documentos$')).wait_for(state='hidden')
