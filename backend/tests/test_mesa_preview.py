import io
import pytest
from fastapi import HTTPException
from PIL import Image
from reportlab.pdfgen.canvas import Canvas
from services.mesa_preview import render_page


def test_render_preserves_page_and_bounds_image():
    stream=io.BytesIO();c=Canvas(stream)
    c.setFillColorRGB(1,0,0);c.rect(0,0,600,900,fill=1);c.showPage()
    c.setFillColorRGB(0,0,1);c.rect(0,0,600,900,fill=1);c.save()
    image=Image.open(io.BytesIO(render_page(stream.getvalue(),2)))
    assert max(image.size)<=2400
    pixel=image.convert('RGB').getpixel((50,50));assert pixel[2]>200 and pixel[0]<50
    with pytest.raises(HTTPException):render_page(stream.getvalue(),3)
    with pytest.raises(HTTPException):render_page(stream.getvalue(),0)
    with pytest.raises(HTTPException):render_page(b'<xml/>',1)
