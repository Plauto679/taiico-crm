import type { JourneyTarget } from './help-journeys';

const normalize = (value: string) => value.normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/\s+/g, ' ').trim().toLowerCase();
export function isJourneyVisible(element: HTMLElement): boolean {
  if (!element.isConnected || !element.getClientRects().length) return false;
  for (let node: HTMLElement | null = element; node; node = node.parentElement) {
    const style = getComputedStyle(node);
    if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0' || node.hidden) return false;
  }
  return true;
}

export function findJourneyTarget(target: JourneyTarget): HTMLElement | null {
  const main = document.querySelector('main');
  if (!main) return null;
  const modals = Array.from(document.querySelectorAll<HTMLElement>('dialog[open], main [aria-modal="true"], main .fixed.inset-0'))
    .filter(element => !element.closest('[data-journey-overlay]') && isJourneyVisible(element));
  // Never highlight a control underneath a real modal.
  const scope = modals.at(-1) ?? (target.selector === 'a[href="/ayuda"]' ? document : main);
  for (const element of scope.querySelectorAll<HTMLElement>(target.selector)) {
    if (element.closest('[data-journey-overlay]')) continue;
    if (target.text && normalize(element.getAttribute('aria-label') || element.textContent || '') !== normalize(target.text)) continue;
    // File controls are often hidden inside the actual clickable label.
    const visible = element.matches('input[type="file"]') ? element.closest('label') ?? element : element;
    if (isJourneyVisible(visible)) return visible;
  }
  return null;
}

export type JourneyRect = { top: number; left: number; width: number; height: number };
export function visibleJourneyRect(element: HTMLElement): JourneyRect | null {
  const box = element.getBoundingClientRect();
  let top = Math.max(4, box.top), left = Math.max(4, box.left);
  let right = Math.min(window.innerWidth - 4, box.right), bottom = Math.min(window.innerHeight - 4, box.bottom);
  for (let parent = element.parentElement; parent; parent = parent.parentElement) {
    const style = getComputedStyle(parent), bounds = parent.getBoundingClientRect();
    if (/(auto|scroll|hidden|clip)/.test(style.overflowY)) { top = Math.max(top, bounds.top); bottom = Math.min(bottom, bounds.bottom); }
    if (/(auto|scroll|hidden|clip)/.test(style.overflowX)) { left = Math.max(left, bounds.left); right = Math.min(right, bounds.right); }
  }
  return right > left && bottom > top ? { top, left, width: right - left, height: bottom - top } : null;
}

export function journeyPanelPosition(rect: JourneyRect | null, width: number, height: number, viewportWidth: number, viewportHeight: number) {
  const gap = 16, margin = 12;
  let left = viewportWidth - width - margin, top = viewportHeight - height - margin;
  if (rect) {
    if (rect.left + rect.width + gap + width <= viewportWidth - margin) { left = rect.left + rect.width + gap; top = rect.top; }
    else if (rect.left - gap - width >= margin) { left = rect.left - gap - width; top = rect.top; }
    else if (rect.top + rect.height + gap + height <= viewportHeight - margin) { left = rect.left; top = rect.top + rect.height + gap; }
    else if (rect.top - gap - height >= margin) { left = rect.left; top = rect.top - gap - height; }
    else { left = margin; top = rect.top > viewportHeight / 2 ? margin : viewportHeight - height - margin; }
  }
  return { left: Math.max(margin, Math.min(left, viewportWidth - width - margin)), top: Math.max(margin, Math.min(top, viewportHeight - height - margin)) };
}
