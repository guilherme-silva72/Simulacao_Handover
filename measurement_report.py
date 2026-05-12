class MeasurementReport:
    __slots__ = ("ue_id", "serving_cell_id", "rsrp_serv", "rsrp_vizinhas", "timestamp")

    def __init__(self, ue_id, serving_cell_id, rsrp_serv, rsrp_vizinhas, timestamp):
        self.ue_id = ue_id
        self.serving_cell_id = serving_cell_id
        self.rsrp_serv = rsrp_serv
        self.rsrp_vizinhas = rsrp_vizinhas
        self.timestamp = timestamp
