from datetime import datetime
from ..repositories.hospital import HospitalRepository

class HospitalService:

    def __init__(self, repository: HospitalRepository):
        self.repository = repository

    # 仅在 SQL 操作成功后调用 save_audit。
    def create_registration(self, data: dict) -> dict:
        # Repository writes the registration and updates the patient's status.
        # 保存挂号并联动患者状态。
        result = self.repository.create_registration(data)
        # 记录业务动作及关联编号，供审计页面查看。
        self.repository.save_audit(
            "registration.created",
            "system",
            {"reg_id": result["reg_id"], "patient_id": result["patient_id"]},
        )
        return result

    # ValueError 由 HTTP 路由转换为对应状态码。
    def call_next(self, department: str = "") -> dict:
        # 选取队列下一人并更新接诊状态。
        result = self.repository.call_next(department)
        # 此分支拒绝继续处理：当前没有待叫号患者。
        if not result:
            raise ValueError("当前没有待叫号患者")
        # 记录业务动作及关联编号，供审计页面查看。
        self.repository.save_audit(
            "registration.called",
            "system",
            {"reg_id": result["reg_id"], "patient_id": result["patient_id"]},
        )
        return result

    def create_record(self, data: dict) -> dict:
        # A saved record is an auditable clinical business event.
        # 保存病历并处理接诊状态。
        result = self.repository.create_record(data)
        # 记录业务动作及关联编号，供审计页面查看。
        self.repository.save_audit(
            "record.created",
            data.get("doctor") or "system",
            {"record_id": result["record_id"], "patient_id": result["patient_id"]},
        )
        return result

    def create_order(self, data: dict) -> dict:
        # 创建待审核医嘱。
        result = self.repository.create_order(data)
        # 记录业务动作及关联编号，供审计页面查看。
        self.repository.save_audit(
            "order.created",
            data.get("doctor") or "system",
            {"order_id": result["order_id"], "patient_id": result["patient_id"]},
        )
        return result

    def occupy_bed(self, ward_id: int, patient_id: int, bed_no: str | None = None) -> dict:
        # 按患者编号读取主档。
        patient = self.repository.get_patient(patient_id)
        # 读取病区并计算空床数和占用数。
        wards = self.repository.list_wards()
        # 校验患者存在且未在其他床位入住。
        self._validate_for_occupy(patient_id, patient, wards)
        # 逐个病区定位目标病区并挑选空床。
        ward, target = self._select_bed(wards, ward_id, bed_no)
        # 修改床位状态并完成双表持久化与审计。
        return self._apply_occupancy(ward_id, ward, target, patient_id, patient["name"])

    def _validate_for_occupy(self, patient_id: int, patient: dict | None, wards: list) -> None:
        # 此分支拒绝继续处理：患者不存在。
        if not patient:
            raise ValueError("患者不存在")
        # 检查涉及的床位是否入住，防止删除或缩容影响患者。
        if any(bed.get("patient_id") == patient_id and bed.get("status") == "occupied" for item in wards for bed in
               item["beds"]):
            raise ValueError("患者已入住床位，请先办理出院后再安排")

    def _select_bed(self, wards: list, ward_id: int, bed_no: str | None) -> tuple[dict, dict]:
        # 逐个病区定位目标或检查已有入住。
        ward = next((item for item in wards if item["ward_id"] == ward_id), None)
        # 此分支拒绝继续处理：病区不存在。
        if not ward:
            raise ValueError("病区不存在")
        # 逐床核对入住患者，只修改符合条件的床位。
        target = next(
            (
                bed
                for bed in ward["beds"]
                if bed.get("status") == "available"
                   and (not bed_no or bed.get("bed_no") == bed_no)
            ),
            None,
        )
        # 此分支拒绝继续处理：没有可用床位。
        if not target:
            raise ValueError("没有可用床位")
        return ward, target

    def _apply_occupancy(self, ward_id: int, ward: dict, target: dict, patient_id: int, patient_name: str) -> dict:
        target.update({"status": "occupied", "patient_id": patient_id, "patient_name": patient_name})
        # 把修改后的床位数组写回病区。
        result = self.repository.update_ward(ward_id, ward["beds"])
        # 局部更新患者字段，未提交字段保留。
        self.repository.update_patient(patient_id, {"status": "住院中"})
        # 记录业务动作及关联编号，供审计页面查看。
        self.repository.save_audit(
            "ward.occupied",
            "system",
            {"ward_id": ward_id, "patient_id": patient_id, "bed_no": target["bed_no"]},
        )
        return result

    def release_bed(self, ward_id: int, patient_id: int) -> dict:
        # 读取病区并计算空床数和占用数。
        wards = self.repository.list_wards()
        # 逐个病区定位目标病区。
        ward = self._locate_ward(wards, ward_id)
        # 把该患者的床位逐床释放，返回是否命中。
        self._release_patient_beds(ward, patient_id)
        # 完成双表持久化与审计。
        return self._persist_release(ward_id, ward, patient_id)

    def _locate_ward(self, wards: list, ward_id: int) -> dict:
        # 逐个病区定位目标或检查已有入住。
        ward = next((item for item in wards if item["ward_id"] == ward_id), None)
        # 此分支拒绝继续处理：病区不存在。
        if not ward:
            raise ValueError("病区不存在")
        return ward

    def _release_patient_beds(self, ward: dict, patient_id: int) -> None:
        changed = False
        # 逐床核对入住患者，只修改符合条件的床位。
        for bed in ward["beds"]:
            # 只释放该患者对应的床位，其他床位保持原状。
            if bed.get("patient_id") == patient_id:
                bed.update({"status": "available", "patient_id": None, "patient_name": None})
                changed = True
        # 此分支拒绝继续处理：没有找到该患者的床位。
        if not changed:
            raise ValueError("没有找到该患者的床位")

    def _persist_release(self, ward_id: int, ward: dict, patient_id: int) -> dict:
        # 把修改后的床位数组写回病区。
        result = self.repository.update_ward(ward_id, ward["beds"])
        # 局部更新患者字段，未提交字段保留。
        self.repository.update_patient(patient_id, {"status": "已出院"})
        # 记录业务动作及关联编号，供审计页面查看。
        self.repository.save_audit(
            "ward.released",
            "system",
            {"ward_id": ward_id, "patient_id": patient_id},
        )
        return result

    def dashboard(self) -> dict:
        # The dashboard combines counts, the active queue and bed occupancy.
        # 汇总业务总量及待处理数量。
        summary = self.repository.dashboard_summary()
        # 按科室、状态或患者过滤并排序队列；仓储层带 LIMIT，避免全表拉取。
        queue = self.repository.list_queue(status="待叫号", limit=8)
        # 读取病区并计算空床数和占用数。
        wards = self.repository.list_wards()
        return {
            "summary": summary,
            "queue": queue,
            "wards": wards,
            "generated_at": datetime.now().isoformat(timespec="seconds"), }