import math

# Você pode usar esta classe como a base genérica ou simplesmente
# implementar o Okumura-Hata diretamente, como farei abaixo.

class OkumuraHataModel:
    """
    Implementa o modelo de propagação Okumura-Hata para perda de percurso (Path Loss).
    Atributos internos foram encapsulados (prefixo _) e expostos via propriedades.
    """

    def __init__(self, frequencia_mhz: float, potencia_tx_dbm: float, 
                 altura_torre_m: float, altura_ue_m: float):
        """
        Inicializa o modelo Okumura-Hata.

        Args:
            frequencia_mhz (float): Frequência portadora em MHz (ex: 900.0).
            potencia_tx_dbm (float): Potência de transmissão da Torre em dBm.
            altura_torre_m (float): Altura da antena da Estação Base (hb) em metros.
            altura_ue_m (float): Altura da antena do Usuário (hm) em metros.
        """
        if not (150 <= frequencia_mhz <= 1500):
            print(f"Atenção: Frequência {frequencia_mhz} MHz está fora do range recomendado (150-1500 MHz).")

        # Atributos encapsulados
        self._f = float(frequencia_mhz)
        self._potencia_tx_dbm = float(potencia_tx_dbm)
        self._hb = float(altura_torre_m)
        self._hm = float(altura_ue_m)

        # Parâmetro de correção para a altura da antena do móvel (a(hm))
        self._a_hm = self._calcular_a_hm()
        self._atualizar_constantes_modelo()
        self._cache_rsrp_por_distancia = {}

        if self._hb < 30 or self._hb > 200:
            print(f"Atenção: Altura da Torre (hb={self._hb}m) fora do range 30-200m.")
        if self._hm < 1 or self._hm > 10:
            print(f"Atenção: Altura do UE (hm={self._hm}m) fora do range 1-10m.")


    # --- Propriedades para acessar/alterar parâmetros (mantendo compatibilidade) ---
    @property
    def f(self) -> float:
        """Frequência em MHz (legado: nome original 'f')."""
        return self._f

    @f.setter
    def f(self, v: float):
        self._f = float(v)
        self._a_hm = self._calcular_a_hm()
        self._atualizar_constantes_modelo()

    @property
    def potencia_tx_dbm(self) -> float:
        return self._potencia_tx_dbm

    @potencia_tx_dbm.setter
    def potencia_tx_dbm(self, v: float):
        self._potencia_tx_dbm = float(v)

    @property
    def hb(self) -> float:
        return self._hb

    @hb.setter
    def hb(self, v: float):
        self._hb = float(v)
        self._atualizar_constantes_modelo()

    @property
    def hm(self) -> float:
        return self._hm

    @hm.setter
    def hm(self, v: float):
        self._hm = float(v)
        self._a_hm = self._calcular_a_hm()
        self._atualizar_constantes_modelo()

    @property
    def a_hm(self) -> float:
        """Fator de correção a(hm) (read-only)."""
        return self._a_hm


    def _calcular_a_hm(self) -> float:
        """
        Fator de correção para a altura efetiva da antena móvel a(hm).
        Para Cidades de Porte Médio (Mid-size cities)
        """
        # a(hm) = (1.1 * log10(f) - 0.7) * hm - (1.56 * log10(f) - 0.8)
        
        log_f = math.log10(self._f)
        
        a_hm = (1.1 * log_f - 0.7) * self._hm - (1.56 * log_f - 0.8)
        return a_hm

    def _atualizar_constantes_modelo(self):
        log_f = math.log10(self._f)
        log_hb = math.log10(self._hb)
        self._coef_a = 69.55 + 26.16 * log_f - 13.82 * log_hb
        self._coef_b = 44.9 - 6.55 * log_hb


    def calcular_path_loss(self, distancia_km: float) -> float:
        """
        Calcula a Perda de Percurso (Path Loss - PL) em dB para Áreas Urbanas.
        
        PL [dB] = A + B * log10(d) - a(hm)
        Onde:
        A = 69.55 + 26.16 * log10(f) - 13.82 * log10(hb)
        B = 44.9 - 6.55 * log10(hb)
        
        Args:
            distancia_km (float): Distância entre a Torre e o Usuário em **quilômetros (km)**.

        Returns:
            float: Perda de Percurso (Path Loss) em dB.
        """
        if distancia_km < 1 or distancia_km > 20:
             # O modelo é mais preciso para distâncias entre 1km e 20km
             pass

        # PL = A + B * log10(d) - a(hm)
        path_loss_db = self._coef_a + self._coef_b * math.log10(distancia_km) - self._a_hm
        
        return path_loss_db


    def calcular_rsrp(self, distancia_m: float) -> float:
        """
        Calcula a Força do Sinal Recebido (RSRP) em dBm.
        
        RSRP [dBm] = P_tx [dBm] - PathLoss [dB]

        Args:
            distancia_m (float): Distância em metros.

        Returns:
            float: Força do Sinal Recebido (RSRP) em dBm.
        """
        distancia_m = float(distancia_m)
        if distancia_m in self._cache_rsrp_por_distancia:
            return self._cache_rsrp_por_distancia[distancia_m]

        # Converte metros para quilômetros, pois o Hata-Okumura usa km
        distancia_km = distancia_m / 1000.0
        
        # Garante que a distância não seja zero, o que causaria log(0)
        if distancia_km == 0:
            return self._potencia_tx_dbm  # Sinal máximo
            
        path_loss = self.calcular_path_loss(distancia_km)
        
        rsrp_dbm = self._potencia_tx_dbm - path_loss
        self._cache_rsrp_por_distancia[distancia_m] = rsrp_dbm
        
        return rsrp_dbm
    
    def calcular_distancia_por_rsrp(self, rsrp_alvo_dbm: float) -> float:
        """
        Inverte o modelo Okumura-Hata para encontrar a distância (em metros)
        onde um determinado RSRP é atingido.
        """
        # 1. Encontra o Path Loss necessário para atingir o RSRP alvo
        # RSRP = Ptx - PL -> PL = Ptx - RSRP
        pl_alvo = self._potencia_tx_dbm - rsrp_alvo_dbm

        # 3. Isola log10(d_km): pl = A + B*log10(d_km) - a_hm
        # log10(d_km) = (pl - A + a_hm) / B
        log10_d_km = (pl_alvo - self._coef_a + self._a_hm) / self._coef_b
        
        distancia_km = 10 ** log10_d_km
        return distancia_km * 1000.0  # Converte para metros

# ----------------------------------------------------------------------

if __name__ == "__main__":
    # Exemplo de Uso:
    f_ex = 900.0          # 900 MHz
    Ptx_ex = 40.0         # Potência de Transmissão de 40 dBm (10W)
    hb_ex = 50.0          # Altura da Torre: 50 m
    hm_ex = 1.5           # Altura do UE: 1.5 m
    
    hata_model = OkumuraHataModel(
        frequencia_mhz=f_ex,
        potencia_tx_dbm=Ptx_ex,
        altura_torre_m=hb_ex,
        altura_ue_m=hm_ex
    )

    distancia_ex = 5000.0  # 5 km (5000 metros)

    rsrp_recebido = hata_model.calcular_rsrp(distancia_ex)
    path_loss_calc = hata_model.calcular_path_loss(distancia_ex / 1000.0)

    print("\n--- Simulação Okumura-Hata ---")
    print(f"Fator de correção a(hm): {hata_model.a_hm:.2f}")
    print(f"Path Loss (5 km): {path_loss_calc:.2f} dB")
    print(f"RSRP Recebido (5 km): {rsrp_recebido:.2f} dBm")
# ...existing code...
