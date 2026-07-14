import math


class BoundingBox:
    """
    Calcula uma bounding box a partir de dois círculos de raios iguais
    (representando o alcance total de duas torres).

    Algoritmo:
      1. Acha os dois pontos onde os círculos se intersectam (P1, P2).
      2. De cada ponto, traça uma reta horizontal até tocar cada círculo,
         obtendo dois pontos por interseção (um em cada círculo) → 4 pontos no total.
      3. Esses 4 pontos formam as diagonais da bounding box.

    Requisito: as torres devem ter raios iguais e uma intersecção real
    (distância entre centros < 2 * raio).
    """

    def __init__(self, torres: list):
        if len(torres) < 2:
            raise ValueError("BoundingBox requer ao menos 2 torres.")

        self.torres = torres[:2]
        t0, t1 = self.torres[0], self.torres[1]

        cx0, cy0 = float(t0.posicao[0]), float(t0.posicao[1])
        cx1, cy1 = float(t1.posicao[0]), float(t1.posicao[1])

        # Raio = área total de cobertura de cada torre (círculo vermelho = limiar crítico de desconexão)
        r0 = t0.obter_raio_limite_critico()
        r1 = t1.obter_raio_limite_critico()

        # Para a geometria funcionar, os raios devem ser iguais (ou muito próximos).
        # Usamos a média como raio único para robustez.
        r = (r0 + r1) / 2.0

        d = math.sqrt((cx1 - cx0) ** 2 + (cy1 - cy0) ** 2)

        if d >= 2 * r:
            raise ValueError(
                f"Os círculos não se intersectam (d={d:.1f}, 2r={2*r:.1f}). "
                "Verifique as posições das torres e o raio de alcance."
            )
        if d == 0:
            raise ValueError("As torres estão na mesma posição; círculos concêntricos não têm intersecção útil.")

        # ── Passo 1: Pontos de intersecção dos dois círculos ──────────────────
        # Coordenada x (ao longo do eixo que liga os dois centros)
        a = d / 2.0                          # distância do centro à linha de intersecção
        h = math.sqrt(r ** 2 - a ** 2)       # metade do comprimento da corda

        # Ponto médio entre os dois centros
        mx = (cx0 + cx1) / 2.0
        my = (cy0 + cy1) / 2.0

        # Vetor unitário perpendicular ao segmento que liga os centros
        dx = (cx1 - cx0) / d
        dy = (cy1 - cy0) / d
        px = -dy   # perpendicular
        py = dx

        # Dois pontos de intersecção
        p1x, p1y = mx + h * px, my + h * py
        p2x, p2y = mx - h * px, my - h * py

        # ── Passo 2: De cada ponto de intersecção, traçar reta horizontal ─────
        # até tocar cada círculo → obtemos os 4 cantos da bbox.
        #
        # Para uma reta y = constante cruzando o círculo centrado em (cx, cy) com raio r:
        #   (x - cx)^2 = r^2 - (y - cy)^2  →  x = cx ± sqrt(r^2 - (y-cy)^2)
        #
        # De P1 (y = p1y):
        corners_p1 = self._intersectar_horizontal(p1y, cx0, cy0, cx1, cy1, r)
        # De P2 (y = p2y):
        corners_p2 = self._intersectar_horizontal(p2y, cx0, cy0, cx1, cy1, r)

        all_x = [c[0] for c in corners_p1 + corners_p2]
        all_y = [c[1] for c in corners_p1 + corners_p2]

        self.x_min = min(all_x)
        self.x_max = max(all_x)
        self.y_min = min(all_y)
        self.y_max = max(all_y)

        # Pontos de intersecção (úteis para debug / visualização)
        self.p1 = (p1x, p1y)
        self.p2 = (p2x, p2y)

    # ──────────────────────────────────────────────────────────────────────────

    def _intersectar_horizontal(self, y_fixo, cx0, cy0, cx1, cy1, r):
        """
        Retorna os dois pontos extremos (um em cada círculo) de uma reta
        horizontal em y = y_fixo intersectando ambos os círculos.
        """
        pontos = []
        for cx, cy in [(cx0, cy0), (cx1, cy1)]:
            delta = r ** 2 - (y_fixo - cy) ** 2
            if delta < 0:
                # A reta não toca este círculo nesta altura — usa a tangente
                delta = 0
            half_chord = math.sqrt(delta)
            # Pegamos o ponto mais externo (mais longe do outro centro)
            x_a = cx - half_chord
            x_b = cx + half_chord
            # O ponto mais externo é o mais distante do centro médio
            mid_x = (cx0 + cx1) / 2.0
            x_ext = x_a if abs(x_a - mid_x) >= abs(x_b - mid_x) else x_b
            pontos.append((x_ext, y_fixo))
        return pontos

    # ──────────────────────────────────────────────────────────────────────────

    def contem(self, x: float, y: float) -> bool:
        """Retorna True se o ponto (x, y) está dentro da bounding box."""
        return self.x_min <= x <= self.x_max and self.y_min <= y <= self.y_max

    def __repr__(self):
        return (
            f"BoundingBox(x=[{self.x_min:.1f}, {self.x_max:.1f}], "
            f"y=[{self.y_min:.1f}, {self.y_max:.1f}])"
        )
