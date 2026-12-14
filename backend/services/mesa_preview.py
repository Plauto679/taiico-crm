"""Private raster previews; serialize PDFium access across worker threads."""
import io
import math
from services.pdfium_lock import pdfium_lock as _LOCK
from fastapi import HTTPException
from PIL import Image, ImageOps
import pypdfium2 as pdfium



def render_page(content, page):
    if not 1 <= page <= 120:
        raise HTTPException(422, 'Página fuera de rango.')
    if not _LOCK.acquire(timeout=10):
        raise HTTPException(429, 'Hay otra vista previa en proceso. Intenta nuevamente.')
    try:
        if content.startswith(b'%PDF-'):
            with pdfium.PdfDocument(content) as document:
                document.init_forms()
                if page > len(document):
                    raise HTTPException(422, 'La página no existe.')
                pdf_page = document[page-1]
                try:
                    width, height = pdf_page.get_size()
                    if not all(math.isfinite(v) and v > 0 for v in (width,height)):
                        raise ValueError('invalid size')
                    bitmap = pdf_page.render(scale=min(3, 2400/max(width,height)))
                    try:
                        picture = bitmap.to_pil().convert('RGB')
                    finally:
                        bitmap.close()
                finally:
                    pdf_page.close()
        elif content.startswith((b'\x89PNG\r\n\x1a\n', b'\xff\xd8\xff')):
            if page != 1:
                raise HTTPException(422, 'La imagen tiene una sola página.')
            with Image.open(io.BytesIO(content)) as original:
                if original.width * original.height > 40_000_000:
                    raise ValueError('image too large')
                picture = ImageOps.exif_transpose(original).convert('RGB')
                picture.thumbnail((2400,2400))
        else:
            raise HTTPException(422, 'La vista de imagen admite PDF, JPG y PNG.')
        try:
            out=io.BytesIO();picture.save(out,format='PNG');return out.getvalue()
        finally:
            picture.close()
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(422, 'No se pudo mostrar la página. Consulta el documento original.') from None
    finally:
        _LOCK.release()
