class DadosHandover:
    __slots__ = ("sucessos", "falhas_ttt", "quedas_ttt", "ping_pongs")
    
    def __init__(self, sucessos=0, falhas_ttt=0, quedas_ttt=0, ping_pongs=0):
        self.sucessos = sucessos
        self.falhas_ttt = falhas_ttt
        self.quedas_ttt = quedas_ttt
        self.ping_pongs = ping_pongs
