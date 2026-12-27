"""Download que continua de onde parou, contra um servidor local que corta a conexão."""
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from pipeline.fontes import baixar

CORPO = bytes(range(256)) * 20_000  # 5 MB


def servidor(cortes, faixa=True, muda=False):
    """Cada item de `cortes` é quantos bytes mandar antes de cortar; None manda tudo."""
    pedidos = []

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            n = len(pedidos)
            pedidos.append(self.headers.get("Range"))
            etag = f'"v{n if muda else 0}"'
            inicio = 0
            if faixa and self.headers.get("Range") and self.headers.get("If-Range") == etag:
                inicio = int(self.headers["Range"][6:-1])
            corpo = CORPO[inicio:]
            self.send_response(206 if inicio else 200)
            if inicio:
                self.send_header("Content-Range", f"bytes {inicio}-{len(CORPO) - 1}/{len(CORPO)}")
            self.send_header("ETag", etag)
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            corte = cortes[n] if n < len(cortes) else None
            self.wfile.write(corpo if corte is None else corpo[:corte])

        def log_message(self, *a):
            pass

    s = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s, f"http://127.0.0.1:{s.server_port}/a", pedidos


@pytest.mark.parametrize("opcoes", [{}, {"faixa": False}, {"muda": True}])
def test_termina_igual_ao_original_depois_de_quedas(tmp_path, opcoes):
    s, url, pedidos = servidor([2_000_000, 1_000_000], **opcoes)
    baixar(url, tmp_path / "a.bin", espera=0)
    s.shutdown()
    assert (tmp_path / "a.bin").read_bytes() == CORPO
    assert len(pedidos) == 3
    if not opcoes:
        assert pedidos == [None, "bytes=2000000-", "bytes=3000000-"]


def test_desiste_quando_nao_chega_nada(tmp_path):
    s, url, pedidos = servidor([0] * 20)
    with pytest.raises(OSError):
        baixar(url, tmp_path / "a.bin", sem_avanco=3, espera=0)
    s.shutdown()
    assert len(pedidos) == 3
    assert not (tmp_path / "a.bin").exists()


def test_avanco_zera_a_contagem(tmp_path):
    s, url, pedidos = servidor([500_000] * 9)
    baixar(url, tmp_path / "a.bin", sem_avanco=3, espera=0)
    s.shutdown()
    assert (tmp_path / "a.bin").read_bytes() == CORPO
    assert len(pedidos) == 10


def test_nao_fica_preso_se_o_servidor_corta_sempre_no_mesmo_ponto(tmp_path):
    s, url, pedidos = servidor([500_000] * 50, faixa=False)
    with pytest.raises(OSError):
        baixar(url, tmp_path / "a.bin", sem_avanco=3, espera=0)
    s.shutdown()
    assert len(pedidos) == 3
