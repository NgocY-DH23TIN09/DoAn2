from fastapi import APIRouter, Depends
from fastapi.responses import Response
import csv
from io import BytesIO, StringIO
from urllib.parse import quote

from backend.database import (
    approvals_collection,
    documents_collection,
    meetings_collection,
    schedules_collection,
    tasks_collection,
    users_collection,
)
from backend.routers.auth import require_module

router = APIRouter(
    prefix="/api/v1/reports",
    tags=["Reports & Analytics"],
    dependencies=[Depends(require_module("reports"))],
)


@router.get("/overview")
def get_analytics_overview():
    total_users = users_collection.count_documents({})
    total_docs = documents_collection.count_documents({})
    pending_docs = documents_collection.count_documents({"status": "pending"})
    approved_docs = documents_collection.count_documents({"status": "approved"})
    rejected_docs = documents_collection.count_documents({"status": "rejected"})

    tasks_todo = tasks_collection.count_documents({"status": "todo"})
    tasks_in_progress = tasks_collection.count_documents({"status": "in_progress"})
    tasks_done = tasks_collection.count_documents({"status": "done"})
    total_tasks = tasks_todo + tasks_in_progress + tasks_done

    pending_approvals = approvals_collection.count_documents({"status": "pending"})
    approved_approvals = approvals_collection.count_documents({"status": "approved"})
    total_meetings = meetings_collection.count_documents({})
    total_schedules = schedules_collection.count_documents({})

    department_name = {"$trim": {"input": {"$ifNull": ["$department", ""]}}}
    dept_pipeline = [
        {
            "$group": {
                "_id": {
                    "$cond": [
                        {"$eq": [department_name, ""]},
                        "Chưa phân phòng",
                        department_name,
                    ]
                },
                "count": {"$sum": 1},
            }
        },
        {"$sort": {"count": -1}},
    ]
    by_department = [
        {"department": row["_id"], "count": row["count"]}
        for row in users_collection.aggregate(dept_pipeline)
    ]

    completion_rate = round((tasks_done / total_tasks) * 100, 1) if total_tasks > 0 else 0.0

    return {
        "kpis": {
            "total_employees": total_users,
            "total_documents": total_docs,
            "pending_documents": pending_docs,
            "approved_documents": approved_docs,
            "rejected_documents": rejected_docs,
            "total_tasks": total_tasks,
            "tasks_done": tasks_done,
            "task_completion_rate": completion_rate,
            "pending_approvals": pending_approvals,
            "approved_approvals": approved_approvals,
            "total_meetings": total_meetings,
            "total_schedules": total_schedules,
        },
        "task_breakdown": {
            "todo": tasks_todo,
            "in_progress": tasks_in_progress,
            "done": tasks_done,
        },
        "employees_by_department": by_department,
    }


@router.get("/export/csv")
def export_reports_csv():
    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(["Loại dữ liệu", "Tên", "Giá trị"])
    writer.writerow(["Nhân viên", "Tổng số", users_collection.count_documents({})])
    writer.writerow(["Văn bản", "Tổng số", documents_collection.count_documents({})])
    writer.writerow(["Công việc", "Tổng số", tasks_collection.count_documents({})])
    writer.writerow(["Công việc", "Đang làm", tasks_collection.count_documents({"status": "in_progress"})])
    writer.writerow(["Công việc", "Hoàn thành", tasks_collection.count_documents({"status": "done"})])
    writer.writerow(["Biên bản cuộc họp", "Tổng số", meetings_collection.count_documents({})])
    writer.writerow(["Lịch làm việc", "Tổng số", schedules_collection.count_documents({})])
    writer.writerow(["Trình ký", "Chờ duyệt", approvals_collection.count_documents({"status": "pending"})])
    writer.writerow(["Trình ký", "Đã duyệt", approvals_collection.count_documents({"status": "approved"})])
    payload = "\ufeff" + output.getvalue()
    filename = quote("bao-cao-nexusoffice.csv", safe="")
    return Response(
        payload,
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}", "Cache-Control": "private, no-store"},
    )


@router.get("/export/xlsx")
def export_reports_xlsx():
    from openpyxl import Workbook
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Báo cáo tổng quan"
    sheet.append(["Loại dữ liệu", "Tên", "Giá trị"])
    sheet.append(["Nhân viên", "Tổng số", users_collection.count_documents({})])
    sheet.append(["Văn bản", "Tổng số", documents_collection.count_documents({})])
    sheet.append(["Công việc", "Tổng số", tasks_collection.count_documents({})])
    sheet.append(["Công việc", "Đang làm", tasks_collection.count_documents({"status": "in_progress"})])
    sheet.append(["Công việc", "Hoàn thành", tasks_collection.count_documents({"status": "done"})])
    sheet.append(["Biên bản cuộc họp", "Tổng số", meetings_collection.count_documents({})])
    sheet.append(["Lịch làm việc", "Tổng số", schedules_collection.count_documents({})])
    sheet.append(["Trình ký", "Chờ duyệt", approvals_collection.count_documents({"status": "pending"})])
    sheet.append(["Trình ký", "Đã duyệt", approvals_collection.count_documents({"status": "approved"})])
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    for column in sheet.columns:
        width = max(len(str(cell.value or "")) for cell in column) + 2
        sheet.column_dimensions[column[0].column_letter].width = min(width, 40)
    output = BytesIO()
    workbook.save(output)
    filename = quote("bao-cao-nexusoffice.xlsx", safe="")
    return Response(
        output.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}", "Cache-Control": "private, no-store"},
    )
