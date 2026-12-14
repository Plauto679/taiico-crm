"""PDFium is not thread-safe, including across different documents."""
import threading

pdfium_lock = threading.Lock()
