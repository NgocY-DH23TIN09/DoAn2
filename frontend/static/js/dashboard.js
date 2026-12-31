function getAuthHeaders(extra = {}) {
    const token = localStorage.getItem("access_token");
    return {
        ...extra,
        ...(token ? { Authorization: `Bearer ${token}` } : {})
    };
}

function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>"']/g, char => ({
        "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
    }[char]));
}

let dashboardUser;
const pendingDecisions = new Set();
const canAccess = module => dashboardUser?.permissions?.includes(module);
const canPerform = (module, action) =>
    ["admin", "manager"].includes(dashboardUser?.role)
    || dashboardUser?.permission_actions?.[module]?.includes(action);
const canReview = () => ["admin", "manager"].includes(dashboardUser?.role);

function configureDashboard(user) {
    dashboardUser = user;
    if (user.role === "admin") {
        document.querySelectorAll("[data-module], [data-assistant]").forEach(element => {
            element.hidden = true;
        });
        document.querySelectorAll("[data-module]").forEach(element => {
            if (element.dataset.module.split(" ").includes("employees")) element.hidden = false;
        });
        document.querySelectorAll("#sidebar-menu > *").forEach(element => {
            const isEmployeeNav = element.dataset.module?.split(" ").includes("employees");
            const isSettingsNav = element.textContent?.includes("Cài đặt & Phân quyền");
            element.hidden = !(isEmployeeNav || isSettingsNav);
        });
        document.getElementById("createEmployeeForm").hidden = false;
        document.getElementById("systemSettingsPanel").hidden = false;
        const adminNotice = document.getElementById("adminRoleNotice");
        if (adminNotice) adminNotice.hidden = false;
        setTimeout(() => {
            if (typeof switchTab === "function") switchTab("employees");
            if (typeof loadEmployees === "function") loadEmployees();
        }, 0);
        return;
    }
    document.querySelectorAll("[data-module]").forEach(element => {
        element.hidden = !element.dataset.module.split(" ").some(canAccess);
    });
    for (const option of document.getElementById("empRole").options) {
        option.disabled =
            user.role === "manager"
                ? option.value !== "employee"
                : user.role === "employee" && option.value !== "employee";
    }
    document.getElementById("createEmployeeForm").hidden = !canPerform("employees", "add");
    document.getElementById("systemSettingsPanel").hidden = !["admin", "manager"].includes(user.role);
    document.querySelectorAll("[data-assistant]").forEach(element => {
        element.hidden = !canAccess("assistant") || !canAccess("documents");
    });
    if (canAccess("documents")) loadDocuments();
}

async function requireSuccessfulResponse(response, fallback) {
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
        const detail = typeof data.detail === "string" ? data.detail : fallback;
        throw new Error(`HTTP ${response.status}. ${detail}`);
    }
    return data;
}

// ================= QUẢN LÝ VĂN BẢN & TRÌNH KÝ =================
async function loadDocuments() {
    const status = document.getElementById("statusFilter")?.value || "";
    const params = new URLSearchParams({ drive_only: "true" });
    if (status) params.set("status", status);
    const url = `/api/documents/?${params}`;

    try {
        const res = await fetch(url, { headers: getAuthHeaders() });
        if (!res.ok) return;
        const docs = await res.json();
        renderDocuments(docs);
    } catch (err) {
        console.error("Lỗi tải văn bản:", err);
    }
}

function renderDocuments(docs) {
    const tbody = document.getElementById("docTableBody");
    if (!tbody) return;
    document.getElementById("totalDocs").innerText = docs.length;
    document.getElementById("pendingDocs").innerText = docs.filter(d => d.status === "pending").length;
    document.getElementById("approvedDocs").innerText = docs.filter(d => d.status === "approved").length;

    if (docs.length === 0) {
        tbody.innerHTML = `<tr><td colspan="4" class="text-center py-4 text-slate-500">Chưa có văn bản nào.</td></tr>`;
        return;
    }

    tbody.innerHTML = docs.map(doc => {
        const badgeMap = {
            pending: '<span class="px-2 py-1 text-xs rounded bg-amber-100 text-amber-800 font-medium">Chờ duyệt</span>',
            approved: '<span class="px-2 py-1 text-xs rounded bg-emerald-100 text-emerald-800 font-medium">Đã duyệt</span>',
            rejected: '<span class="px-2 py-1 text-xs rounded bg-rose-100 text-rose-800 font-medium">Từ chối</span>'
        };

        const aiBox = doc.ai_summary
            ? `<div class="text-xs text-slate-600 bg-slate-50 p-2 rounded mt-1 border-l-2 border-indigo-500"><strong>AI Tóm tắt:</strong> ${escapeHtml(doc.ai_summary)}</div>`
            : "";

        const fileLink = doc.file_path
            ? `<button type="button" onclick="downloadDocumentFile('${doc.id}')" class="px-2 py-1 text-xs border rounded hover:bg-slate-100 mr-1">Xem file</button>`
            : "";

        const actionBtns = doc.status === "pending" && canReview()
            ? `<button data-decision="${doc.id}" class="px-2 py-1 text-xs bg-emerald-600 text-white rounded hover:bg-emerald-700 mr-1" onclick="reviewDoc('${doc.id}', 'approved')">Duyệt</button>
               <button data-decision="${doc.id}" class="px-2 py-1 text-xs border border-rose-300 text-rose-600 rounded hover:bg-rose-50" onclick="reviewDoc('${doc.id}', 'rejected')">Từ chối</button>`
            : "";
        const crudBtns = `
            <button type="button" class="px-2 py-1 text-xs text-indigo-700 border rounded mr-1" onclick="editDocument('${doc.id}', ${JSON.stringify(doc.title).replaceAll('"', '&quot;')})">Sửa</button>
            ${["admin", "manager"].includes(dashboardUser.role) ? `<button type="button" class="px-2 py-1 text-xs text-rose-700 border rounded" onclick="deleteDocument('${doc.id}')">Xóa</button>` : ""}
        `;

        return `
            <tr>
                <td class="px-4 py-3 font-bold text-indigo-600 text-sm">${escapeHtml(doc.doc_number)}</td>
                <td class="px-4 py-3">
                    <div class="font-semibold text-sm">${escapeHtml(doc.storage_provider === "google_drive" ? doc.file_name || doc.title : doc.title)}</div>
                    ${aiBox}
                </td>
                <td class="px-4 py-3">${badgeMap[doc.status] || escapeHtml(doc.status)}</td>
                <td class="px-4 py-3">${fileLink}${actionBtns}${crudBtns}</td>
            </tr>
        `;
    }).join("");
}

document.getElementById("createDocForm")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = document.getElementById("submitBtn");
    btn.disabled = true;
    btn.innerText = "Đang lưu văn bản…";

    const formData = new FormData(e.target);
    try {
        const res = await fetch("/api/documents/", {
            method: "POST",
            body: formData,
            headers: getAuthHeaders()
        });
        if (!res.ok) {
            const err = await res.json();
            alert(err.detail || "Có lỗi xảy ra!");
        } else {
            e.target.reset();
            loadDocuments();
        }
    } catch (err) {
        alert("Lỗi kết nối máy chủ.");
    } finally {
        btn.disabled = false;
        btn.innerText = "Lưu văn bản";
    }
});

async function editDocument(docId, currentTitle) {
    const title = prompt("Tiêu đề văn bản", currentTitle);
    if (title === null) return;
    const response = await fetch(`/api/v1/documents/${docId}`, {
        method: "PATCH",
        headers: getAuthHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({ title: title.trim() }),
    });
    if (response.ok) await loadDocuments();
    else alert((await response.json()).detail || "Không thể sửa văn bản.");
}

async function deleteDocument(docId) {
    if (!confirm("Xóa văn bản này?")) return;
    const response = await fetch(`/api/v1/documents/${docId}`, {
        method: "DELETE",
        headers: getAuthHeaders(),
    });
    if (response.ok) await loadDocuments();
    else alert((await response.json()).detail || "Không thể xóa văn bản.");
}

async function reviewDoc(docId, action) {
    if (!canReview()) return;
    await submitDecision(docId, "documentDecisionStatus", async () => {
        const response = await fetch(`/api/documents/${docId}/approve?action=${action}`, {
            method: "PUT", headers: getAuthHeaders()
        });
        await requireSuccessfulResponse(response, "Không thể cập nhật trạng thái văn bản.");
    }, loadDocuments);
}

async function submitDecision(id, statusId, send, refresh) {
    if (pendingDecisions.has(id)) return;
    pendingDecisions.add(id);
    const status = document.getElementById(statusId);
    status.textContent = "Đang lưu quyết định…";
    const buttons = [...document.querySelectorAll("[data-decision]")].filter(button => button.dataset.decision === id);
    buttons.forEach(button => { button.disabled = true; });
    try {
        await send();
        status.textContent = "Đã lưu quyết định.";
        playNotification();
        await refresh();
    } catch (err) {
        status.textContent = err.message || "Không thể kết nối máy chủ.";
        if (status.textContent.startsWith("HTTP 409")) await refresh();
    } finally {
        pendingDecisions.delete(id);
        buttons.forEach(button => { button.disabled = false; });
    }
}

// ================= 1. LỊCH LÀM VIỆC =================
async function loadSchedules() {
    const res = await fetch("/api/v1/schedules/", { headers: getAuthHeaders() });
    if (!res.ok) return;
    const items = await res.json();
    const box = document.getElementById("scheduleList");
    if (!items.length) {
        box.innerHTML = '<p class="text-slate-400">Chưa có lịch làm việc nào.</p>';
        return;
    }
    box.innerHTML = items.map(s => `
        <div class="p-3 border border-slate-200 rounded-lg flex justify-between items-center">
            <div>
                <div class="font-semibold text-slate-800">${escapeHtml(s.title)} <span class="text-xs bg-indigo-50 text-indigo-700 px-2 py-0.5 rounded">${escapeHtml(s.scope)}</span></div>
                <div class="text-xs text-slate-500 mt-1">🕒 ${new Date(s.start_time).toLocaleString("vi-VN", {timeZone: "Asia/Ho_Chi_Minh"})} → ${new Date(s.end_time).toLocaleString("vi-VN", {timeZone: "Asia/Ho_Chi_Minh"})} | 📍 ${escapeHtml(s.location)}</div>
            </div>
            <div class="flex gap-2">
                <button onclick="editSchedule('${s.id}', ${JSON.stringify(s.title).replaceAll('"', '&quot;')})" class="text-xs text-indigo-600 hover:underline">Sửa</button>
                <button onclick="deleteSchedule('${s.id}')" class="text-xs text-rose-600 hover:underline">Xóa</button>
            </div>
        </div>
    `).join("");
}

document.getElementById("createScheduleForm")?.addEventListener("submit", async e => {
    e.preventDefault();
    const res = await fetch("/api/v1/schedules/", {
        method: "POST",
        headers: getAuthHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({
            title: document.getElementById("schedTitle").value,
            start_time: `${document.getElementById("schedStart").value}+07:00`,
            end_time: `${document.getElementById("schedEnd").value}+07:00`,
            scope: document.getElementById("schedScope").value,
            location: document.getElementById("schedLocation").value
        })
    });
    if (res.ok) { e.target.reset(); loadSchedules(); }
    else { const d = await res.json(); alert(d.detail || "Lỗi tạo lịch"); }
});

async function editSchedule(id, currentTitle) {
    const title = prompt("Tên lịch làm việc", currentTitle);
    if (title === null) return;
    const response = await fetch(`/api/v1/schedules/${id}`, {
        method: "PATCH",
        headers: getAuthHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({ title: title.trim() }),
    });
    if (response.ok) await loadSchedules();
    else alert((await response.json()).detail || "Không thể sửa lịch.");
}

async function deleteSchedule(id) {
    const res = await fetch(`/api/v1/schedules/${id}`, { method: "DELETE", headers: getAuthHeaders() });
    if (res.ok) loadSchedules();
}

// ================= 2. QUẢN LÝ NHÂN VIÊN =================

async function loadApprovals() {
    if (!canAccess("approvals")) return;
    const list = document.getElementById("approvalList");
    const select = document.getElementById("approvalApprover");
    const select2 = document.getElementById("approvalApprover2");
    const form = document.getElementById("createApprovalForm");
    form.hidden = !canPerform("approvals", "add");
    try {
        const approversResponse = await fetch("/api/v1/approvals/approvers", { headers: getAuthHeaders() });
        const approvers = await requireSuccessfulResponse(approversResponse, "Không tải được danh sách người duyệt.");
        const selected = select.value;
        const selected2 = select2.value;
        const options = approvers.map(person => new Option(person.name, person.id));
        select.replaceChildren(new Option("Chọn người duyệt cấp 1", ""), ...options.map(option => option.cloneNode(true)));
        select2.replaceChildren(new Option("Không chọn cấp 2", ""), ...options.map(option => option.cloneNode(true)));
        if (approvers.some(person => person.id === selected)) select.value = selected;
        if (approvers.some(person => person.id === selected2)) select2.value = selected2;
        let items = [];
        try {
            const itemsResponse = await fetch("/api/v1/approvals/", { headers: getAuthHeaders() });
            items = await requireSuccessfulResponse(itemsResponse, "Không tải được hồ sơ trình ký.");
        } catch (error) {
            list.textContent = error.message || "Không thể tải phiếu trình ký.";
            return;
        }
        const labels = { pending: "Chờ duyệt", approved: "Đã duyệt", rejected: "Từ chối" };
        list.innerHTML = items.map(item => {
            const stage = item.approval_stage || 1;
            const currentApproverId = item.approver_ids?.[stage - 1] || item.approver_id;
            const mayDecide = item.status === "pending"
                && canPerform("approvals", "edit")
                && (dashboardUser.role === "admin" || currentApproverId === dashboardUser.id);
            const approverNames = item.approver_names?.length ? item.approver_names : [item.approver_name];
            return `<article class="rounded-lg border border-slate-200 p-3">
                <div class="flex flex-wrap justify-between gap-2 text-sm font-semibold">
                    <h4>${escapeHtml(item.title)}</h4><span>${escapeHtml(labels[item.status] || item.status)}</span>
                </div>
                <p class="text-xs text-slate-500 break-all">${escapeHtml(item.code)} · ${escapeHtml(item.requester_name)} → ${escapeHtml(approverNames.join(" → "))}</p>
                ${item.approver_ids?.length > 1 ? `<p class="text-xs text-indigo-700 mt-1">Cấp ký hiện tại: ${stage}/${item.approver_ids.length}</p>` : ""}
                <p class="text-sm whitespace-pre-wrap break-words mt-2">${escapeHtml(item.content)}</p>
                ${mayDecide ? `<div class="mt-2 flex gap-2">
                    <button type="button" class="rounded bg-emerald-700 px-3 py-1 text-white disabled:opacity-50" data-decision="${item.id}" onclick="decideApproval('${item.id}', 'approved')">Duyệt phiếu</button>
                    <button type="button" class="rounded border border-rose-300 px-3 py-1 text-rose-700 disabled:opacity-50" data-decision="${item.id}" onclick="decideApproval('${item.id}', 'rejected')">Từ chối phiếu</button>
                </div>` : ""}
            </article>`;
        }).join("") || '<p class="text-slate-500 text-sm">Chưa có phiếu trình ký.</p>';
    } catch (error) {
        list.textContent = error.message || "Không thể tải phiếu trình ký.";
    }
}

document.getElementById("createApprovalForm").addEventListener("submit", async event => {
    event.preventDefault();
    const form = event.currentTarget;
    const button = form.querySelector('button[type="submit"]');
    if (button.disabled) return;
    button.disabled = true;
    const status = document.getElementById("approvalActionStatus");
    status.textContent = "Đang gửi phiếu…";
    try {
        const data = Object.fromEntries(new FormData(form));
        const approverIds = [data.approver_id, data.approver_id_2].filter(Boolean);
        delete data.approver_id_2;
        data.approver_ids = approverIds;
        const response = await fetch("/api/v1/approvals/", {
            method: "POST", headers: getAuthHeaders({ "Content-Type": "application/json" }),
            body: JSON.stringify(data)
        });
        const item = await requireSuccessfulResponse(response, "Không gửi được phiếu trình ký.");
        status.textContent = `Đã gửi phiếu ${item.code}.`;
        form.reset();
        await loadApprovals();
    } catch (error) {
        status.textContent = error.message;
    } finally {
        button.disabled = false;
    }
});

async function decideApproval(id, action) {
    await submitDecision(id, "approvalActionStatus", async () => {
        const response = await fetch(`/api/v1/approvals/${id}/decide`, {
            method: "POST", headers: getAuthHeaders({ "Content-Type": "application/json" }),
            body: JSON.stringify({ action })
        });
        await requireSuccessfulResponse(response, "Không thể lưu quyết định trình ký.");
    }, loadApprovals);
}

async function loadEmployees() {
    const res = await fetch("/api/v1/employees/", { headers: getAuthHeaders() });
    if (!res.ok) return;
    const list = await res.json();
    document.getElementById("employeeTableBody").innerHTML = list.map(u => `
        <tr>
            <td class="p-3 font-medium">${escapeHtml(u.full_name)}</td>
            <td class="p-3 text-slate-600">${escapeHtml(u.email)}</td>
            <td class="p-3">${escapeHtml(u.department)}</td>
            <td class="p-3"><span class="px-2 py-0.5 rounded text-xs bg-slate-100 font-semibold">${escapeHtml(u.role)}</span></td>
            <td class="p-3">${u.is_active ? '<span class="text-emerald-600 font-medium">Hoạt động</span>' : '<span class="text-rose-600">Đã khóa</span>'}</td>
            <td class="p-3">
                ${canPerform("employees", "edit") ? `
                    <button type="button" class="text-xs text-indigo-700 hover:underline" onclick="editEmployee('${u.id}', ${JSON.stringify(u.full_name).replaceAll('"', '&quot;')}, ${JSON.stringify(u.phone || '').replaceAll('"', '&quot;')}, ${JSON.stringify(u.position || '').replaceAll('"', '&quot;')}, ${JSON.stringify(u.department || '').replaceAll('"', '&quot;')}, ${JSON.stringify(u.role).replaceAll('"', '&quot;')})">Sửa</button>
                    <button type="button" class="text-xs text-indigo-700 hover:underline ml-2" onclick="toggleEmployee('${u.id}', ${u.is_active})">${u.is_active ? "Khóa" : "Mở khóa"}</button>
                    <button type="button" class="text-xs text-slate-700 hover:underline ml-2" onclick="resetEmployeePassword('${u.id}')">Đặt mật khẩu</button>
                ` : ""}
                ${canPerform("employees", "delete") && dashboardUser.id !== u.id ? `<button type="button" class="text-xs text-rose-700 hover:underline ml-2" onclick="deleteEmployee('${u.id}')">Xóa</button>` : ""}
            </td>
        </tr>
    `).join("");
}

document.getElementById("createEmployeeForm")?.addEventListener("submit", async e => {
    e.preventDefault();
    const res = await fetch("/api/v1/employees/", {
        method: "POST",
        headers: getAuthHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({
            full_name: document.getElementById("empName").value,
            email: document.getElementById("empEmail").value,
            phone: document.getElementById("empPhone").value || null,
            department: document.getElementById("empDept").value,
            role: document.getElementById("empRole").value
        })
    });

    async function loadDepartments() {
        const list = document.getElementById("departmentList");
        if (!list) return;
        try {
            const response = await fetch("/api/v1/employees/departments", { headers: getAuthHeaders() });
            const departments = await response.json();
            if (!response.ok) throw new Error(departments.detail || "Không tải được phòng ban.");
            list.innerHTML = departments.map(department =>
                `<span class="inline-flex items-center gap-2 rounded-full border border-slate-200 bg-slate-50 px-3 py-1">
                    ${escapeHtml(department.name)}
                    ${dashboardUser.role === "admin" ? `<button type="button" class="text-rose-600" onclick="deleteDepartment('${department.id}')">×</button>` : ""}
                </span>`
            ).join("");
        } catch (error) {
            list.textContent = error.message;
        }
    }

    document.getElementById("createDepartmentForm")?.addEventListener("submit", async event => {
        event.preventDefault();
        const response = await fetch("/api/v1/employees/departments", {
            method: "POST",
            headers: getAuthHeaders({ "Content-Type": "application/json" }),
            body: JSON.stringify({
                name: document.getElementById("departmentName").value,
                description: document.getElementById("departmentDescription").value,
            }),
        });
        const data = await response.json();
        if (!response.ok) alert(data.detail || "Không thể tạo phòng ban.");
        else {
            event.currentTarget.reset();
            await loadDepartments();
        }
    });

    async function deleteDepartment(departmentId) {
        if (!confirm("Xóa phòng ban này?")) return;
        const response = await fetch(`/api/v1/employees/departments/${departmentId}`, {
            method: "DELETE",
            headers: getAuthHeaders(),
        });
        if (response.ok) await loadDepartments();
        else alert((await response.json()).detail || "Không thể xóa phòng ban.");
    }
    const data = await res.json();
    if (res.ok) { alert("Đã tạo nhân viên (Mật khẩu mặc định: Welcome@123)"); e.target.reset(); loadEmployees(); }
    else { alert(data.detail || "Không thể thêm nhân viên"); }
});

async function toggleEmployee(employeeId, isActive) {
    try {
        const response = await fetch(`/api/v1/employees/${employeeId}`, {
            method: "PATCH",
            headers: getAuthHeaders({ "Content-Type": "application/json" }),
            body: JSON.stringify({ is_active: !isActive }),
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || "Không thể cập nhật nhân viên.");
        await loadEmployees();
    } catch (error) {
        alert(error.message);
    }
}

async function resetEmployeePassword(employeeId) {
    const password = prompt("Nhập mật khẩu mới tối thiểu 8 ký tự:");
    if (!password) return;
    try {
        const response = await fetch(`/api/v1/employees/${employeeId}`, {
            method: "PATCH",
            headers: getAuthHeaders({ "Content-Type": "application/json" }),
            body: JSON.stringify({ password }),
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || "Không thể đặt lại mật khẩu.");
        alert("Đã đặt lại mật khẩu nhân viên.");
    } catch (error) {
        alert(error.message);
    }
}

async function editEmployee(employeeId, currentName, currentPhone, currentPosition, currentDepartment, currentRole) {
    const fullName = prompt("Họ và tên", currentName);
    if (fullName === null) return;
    if (!fullName.trim()) {
        alert("Họ và tên không được để trống.");
        return;
    }
    const phone = prompt("Số điện thoại", currentPhone || "");
    if (phone === null) return;
    const position = prompt("Chức vụ", currentPosition || "");
    if (position === null) return;
    const department = prompt("Phòng ban", currentDepartment || "");
    if (department === null) return;
    const payload = {
        full_name: fullName.trim(),
        phone: phone.trim() || null,
        position: position.trim(),
        department: department.trim(),
    };
    if (["admin", "manager"].includes(dashboardUser.role)) {
        const role = prompt("Vai trò (employee, manager, admin)", currentRole);
        if (role === null) return;
        if (!["employee", "manager", "admin"].includes(role.trim())) {
            alert("Vai trò không hợp lệ.");
            return;
        }
        payload.role = role.trim();
    }
    try {
        const response = await fetch(`/api/v1/employees/${employeeId}`, {
            method: "PATCH",
            headers: getAuthHeaders({ "Content-Type": "application/json" }),
            body: JSON.stringify(payload),
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || "Không thể sửa nhân viên.");
        await loadEmployees();
    } catch (error) {
        alert(error.message);
    }
}

async function deleteEmployee(employeeId) {
    if (!confirm("Xóa tài khoản nhân viên này?")) return;
    try {
        const response = await fetch(`/api/v1/employees/${employeeId}`, {
            method: "DELETE",
            headers: getAuthHeaders(),
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || "Không thể xóa nhân viên.");
        await loadEmployees();
    } catch (error) {
        alert(error.message);
    }
}

// ================= 3. BÁO CÁO THỐNG KÊ & BIỂU ĐỒ =================
let deptChartInstance = null;
let taskDocChartInstance = null;
let overviewBarChartInstance = null;

async function exportReportsCsv() {
    try {
        const response = await fetch("/api/v1/reports/export/csv", { headers: getAuthHeaders() });
        if (!response.ok) throw new Error("Không thể xuất báo cáo.");
        const url = URL.createObjectURL(await response.blob());
        const link = document.createElement("a");
        link.href = url;
        link.download = "bao-cao-nexusoffice.csv";
        link.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (error) {
        alert(error.message);
    }
}

async function exportReportsXlsx() {
    try {
        const response = await fetch("/api/v1/reports/export/xlsx", { headers: getAuthHeaders() });
        if (!response.ok) throw new Error("Không thể xuất báo cáo Excel.");
        const url = URL.createObjectURL(await response.blob());
        const link = document.createElement("a");
        link.href = url;
        link.download = "bao-cao-nexusoffice.xlsx";
        link.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (error) {
        alert(error.message);
    }
}

async function loadReports() {
    const status = document.getElementById("reportsStatus");
    status.textContent = "";
    status.classList.add("hidden");
    let data;
    try {
        const response = await fetch("/api/v1/reports/overview", { headers: getAuthHeaders() });
        data = await requireSuccessfulResponse(response, "Không tải được báo cáo thống kê.");
    } catch (error) {
        status.textContent = error instanceof Error ? error.message : String(error);
        status.classList.remove("hidden");
        return;
    }
    const k = data.kpis;
    const t = data.task_breakdown || { todo: 0, in_progress: 0, done: 0 };

    // 1. Render 4 thẻ KPI
    document.getElementById("reportKpiCards").innerHTML = `
        <div class="bg-white p-4 rounded-xl border shadow-sm"><div class="text-xs text-slate-500">Tổng nhân sự</div><div class="text-2xl font-bold mt-1">${k.total_employees}</div></div>
        <div class="bg-white p-4 rounded-xl border shadow-sm"><div class="text-xs text-slate-500">Tổng văn bản</div><div class="text-2xl font-bold text-indigo-600 mt-1">${k.total_documents}</div></div>
        <div class="bg-white p-4 rounded-xl border shadow-sm"><div class="text-xs text-slate-500">Tỷ lệ hoàn thành việc</div><div class="text-2xl font-bold text-emerald-600 mt-1">${k.task_completion_rate}%</div></div>
        <div class="bg-white p-4 rounded-xl border shadow-sm"><div class="text-xs text-slate-500">Biên bản cuộc họp</div><div class="text-2xl font-bold text-amber-600 mt-1">${k.total_meetings}</div></div>
    `;

    if (typeof Chart === "undefined") return;

    const isDark = document.body.classList.contains("dark-theme");
    const textColor = isDark ? "#cbd5e1" : "#475569";
    const gridColor = isDark ? "rgba(148, 163, 184, 0.15)" : "rgba(148, 163, 184, 0.25)";

    // 2. Biểu đồ Doughnut: Nhân sự theo phòng ban
    const deptCtx = document.getElementById("deptChart")?.getContext("2d");
    if (deptCtx) {
        if (deptChartInstance) deptChartInstance.destroy();
        deptChartInstance = new Chart(deptCtx, {
            type: "doughnut",
            data: {
                labels: data.employees_by_department.map(d => d.department),
                datasets: [{
                    data: data.employees_by_department.map(d => d.count),
                    backgroundColor: ["#6366f1", "#10b981", "#f59e0b", "#ec4899", "#06b6d4", "#8b5cf6"],
                    borderWidth: 0
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: { position: "right", labels: { color: textColor, boxWidth: 12 } }
                }
            }
        });
    }

    // 3. Biểu đồ Cột: Tiến độ công việc & Văn bản
    const taskCtx = document.getElementById("taskDocChart")?.getContext("2d");
    if (taskCtx) {
        if (taskDocChartInstance) taskDocChartInstance.destroy();
        taskDocChartInstance = new Chart(taskCtx, {
            type: "bar",
            data: {
                labels: ["Chờ làm (Todo)", "Đang làm", "Hoàn thành", "VB Chờ duyệt", "VB Đã duyệt", "VB Từ chối"],
                datasets: [{
                    label: "Số lượng",
                    data: [t.todo, t.in_progress, t.done, k.pending_documents, k.approved_documents, k.rejected_documents],
                    backgroundColor: ["#94a3b8", "#3b82f6", "#10b981", "#f59e0b", "#6366f1", "#ef4444"],
                    borderRadius: 6
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: { legend: { display: false } },
                scales: {
                    x: { ticks: { color: textColor }, grid: { display: false } },
                    y: { beginAtZero: true, ticks: { color: textColor, stepSize: 1 }, grid: { color: gridColor } }
                }
            }
        });
    }

    // 4. Biểu đồ Cột ngang: Tổng hợp toàn hệ thống
    const ovCtx = document.getElementById("overviewBarChart")?.getContext("2d");
    if (ovCtx) {
        if (overviewBarChartInstance) overviewBarChartInstance.destroy();
        overviewBarChartInstance = new Chart(ovCtx, {
            type: "bar",
            data: {
                labels: ["Nhân sự", "Công việc", "Văn bản", "Trình ký chờ duyệt", "Biên bản họp", "Lịch làm việc"],
                datasets: [{
                    label: "Tổng số bản ghi",
                    data: [
                        k.total_employees,
                        k.total_tasks,
                        k.total_documents,
                        k.pending_approvals,
                        k.total_meetings,
                        k.total_schedules
                    ],
                    backgroundColor: "rgba(99, 102, 241, 0.85)",
                    borderRadius: 6
                }]
            },
            options: {
                indexAxis: "y",
                responsive: true,
                maintainAspectRatio: false,
                plugins: { legend: { display: false } },
                scales: {
                    x: { beginAtZero: true, ticks: { color: textColor, stepSize: 1 }, grid: { color: gridColor } },
                    y: { ticks: { color: textColor }, grid: { display: false } }
                }
            }
        });
    }
}
// ================= 4. CÀI ĐẶT, GIAO DIỆN SÁNG/TỐI & NGÔN NGỮ =================
let currentTheme = localStorage.getItem("ui_theme") || "light";
let currentLang = localStorage.getItem("ui_lang") || "vi";
const soundPreference = document.getElementById("cfgSound");
soundPreference.checked = localStorage.getItem("ui_notification_sound") === "on";
let notificationAudio;
soundPreference.addEventListener("change", () => {
    localStorage.setItem("ui_notification_sound", soundPreference.checked ? "on" : "off");
    playNotification();
});

function playNotification() {
    if (!soundPreference.checked || !window.AudioContext) return;
    notificationAudio ||= new AudioContext();
    notificationAudio.resume().then(() => {
        const tone = notificationAudio.createOscillator();
        const gain = notificationAudio.createGain();
        const now = notificationAudio.currentTime;
        tone.frequency.value = 660;
        gain.gain.setValueAtTime(0.07, now);
        gain.gain.exponentialRampToValueAtTime(0.001, now + 0.16);
        tone.connect(gain).connect(notificationAudio.destination);
        tone.start(now);
        tone.stop(now + 0.16);
    }).catch(() => {});
}

const I18N_DICT = {
    vi: {
        pref_title: "Giao diện & Ngôn ngữ",
        pref_desc: "Tùy chỉnh trải nghiệm hiển thị cá nhân của bạn trên hệ thống.",
        theme_label: "Chế độ hiển thị (Sáng / Tối)",
        theme_light: "Chế độ Sáng",
        theme_dark: "Chế độ Tối",
        lang_label: "Ngôn ngữ hiển thị",
        notif_sound: "Âm thanh khi gửi tin nhắn hoặc lưu quyết định",
        sys_title: "Cấu Hình Hệ Thống & Phân Quyền",
        sys_desc: "Thiết lập chung áp dụng cho toàn bộ không gian làm việc.",
        org_label: "Tên tổ chức / Doanh nghiệp",
        ai_auto_label: "Tự động tóm tắt tài liệu mới",
        two_step_label: "Bật trình ký duyệt hai cấp",
        btn_save_cfg: "Lưu toàn bộ cài đặt"
    },
    en: {
        pref_title: "Appearance & Language",
        pref_desc: "Customize your personal display preferences across the workspace.",
        theme_label: "Display Theme (Light / Dark)",
        theme_light: "Light Mode",
        theme_dark: "Dark Mode",
        lang_label: "Display Language",
        notif_sound: "Sound after sending a message or saving a decision",
        sys_title: "System Configuration & Permissions",
        sys_desc: "Global settings applied across the entire organization.",
        org_label: "Organization / Company Name",
        ai_auto_label: "Auto-summarize new documents",
        two_step_label: "Enable two-step approval",
        btn_save_cfg: "Save All Settings"
    }
};

function previewTheme(theme) {
    currentTheme = theme === "dark" ? "dark" : "light";
    localStorage.setItem("ui_theme", currentTheme);
    document.body.classList.toggle("dark-theme", currentTheme === "dark");

    const btnLight = document.getElementById("btnThemeLight");
    const btnDark = document.getElementById("btnThemeDark");
    if (btnLight && btnDark) {
        if (currentTheme === "dark") {
            btnDark.className = "flex items-center justify-center gap-2 py-2.5 px-4 rounded-lg border-2 border-indigo-500 bg-indigo-950 text-indigo-300 text-sm font-semibold transition";
            btnLight.className = "flex items-center justify-center gap-2 py-2.5 px-4 rounded-lg border border-slate-600 text-slate-300 text-sm font-semibold transition";
        } else {
            btnLight.className = "flex items-center justify-center gap-2 py-2.5 px-4 rounded-lg border-2 border-indigo-600 bg-indigo-50 text-indigo-700 text-sm font-semibold transition";
            btnDark.className = "flex items-center justify-center gap-2 py-2.5 px-4 rounded-lg border border-slate-200 text-slate-700 text-sm font-semibold hover:bg-slate-50 transition";
        }
    }
}

function applyLanguage(lang) {
    currentLang = lang === "en" ? "en" : "vi";
    localStorage.setItem("ui_lang", currentLang);
    const dict = I18N_DICT[currentLang];
    document.querySelectorAll("[data-i18n]").forEach(el => {
        const key = el.getAttribute("data-i18n");
        if (dict[key]) el.textContent = dict[key];
    });
}

// Khởi tạo giao diện Sáng/Tối & Ngôn ngữ ngay khi mở trang
document.addEventListener("DOMContentLoaded", () => {
    previewTheme(currentTheme);
    applyLanguage(currentLang);

    document.getElementById("changePasswordForm")?.addEventListener("submit", async event => {
        event.preventDefault();
        const currentPassword = document.getElementById("currentPassword").value;
        const newPassword = document.getElementById("newPassword").value;
        try {
            const response = await fetch("/api/auth/change-password", {
                method: "POST",
                headers: getAuthHeaders({ "Content-Type": "application/json" }),
                body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
            });
            const data = await response.json();
            if (!response.ok) throw new Error(data.detail || "Không thể đổi mật khẩu.");
            alert(data.message);
            event.currentTarget.reset();
        } catch (error) {
            alert(error.message);
        }
    });

});

async function loadSessions() {
    const list = document.getElementById("sessionList");
    if (!list) return;
    const response = await fetch("/api/auth/sessions", { headers: getAuthHeaders() });
    const sessions = await response.json();
    if (!response.ok) {
        list.textContent = sessions.detail || "Không tải được phiên đăng nhập.";
        return;
    }
    list.innerHTML = sessions.map(session =>
        `<div class="border-b border-slate-100 py-1">
            Phiên tạo lúc ${escapeHtml(new Date(session.created_at).toLocaleString("vi-VN"))}
        </div>`
    ).join("") || '<p class="text-slate-400">Không có phiên hoạt động.</p>';
}

async function revokeSessions() {
    if (!confirm("Thu hồi tất cả phiên đăng nhập, bao gồm thiết bị này?")) return;
    const response = await fetch("/api/auth/sessions", { method: "DELETE", headers: getAuthHeaders() });
    if (response.ok) {
        localStorage.removeItem("access_token");
        window.location.replace("/login");
    } else {
        alert((await response.json()).detail || "Không thể thu hồi phiên.");
    }
}

async function logoutSession() {
    await fetch("/api/auth/logout", { method: "POST", headers: getAuthHeaders() });
    localStorage.removeItem("access_token");
    window.location.replace("/login");
}

async function loadSettings() {
    previewTheme(currentTheme);
    const langSelect = document.getElementById("cfgLanguage");
    if (langSelect) langSelect.value = currentLang;

    if (!["admin", "manager"].includes(dashboardUser?.role)) return;
    if (dashboardUser.role === "manager") {
        ["cfgOrgName", "cfgAiAuto", "cfgTwoStep", "permissionMatrix", "saveSystemSettings"].forEach(id => {
            const element = document.getElementById(id);
            if (element) element.hidden = true;
        });
        await loadUserPermissions();
        return;
    }
    const status = document.getElementById("settingsStatus");
    const saveButton = document.getElementById("saveSystemSettings");
    saveButton.disabled = true;
    try {
        const res = await fetch("/api/v1/settings/", { headers: getAuthHeaders() });
        const cfg = await requireSuccessfulResponse(res, "Không tải được cài đặt hệ thống.");
        document.getElementById("cfgOrgName").value = cfg.organization_name || "";
        document.getElementById("cfgAiAuto").checked = Boolean(cfg.ai_auto_summarize);
        document.getElementById("cfgTwoStep").checked = Boolean(cfg.require_two_step_approval);
        renderPermissionMatrix(cfg.permissions);
        await loadUserPermissions();
        status.textContent = "";
        saveButton.disabled = false;
    } catch (error) {
        status.textContent = error.message;
    }
}

async function loadUserPermissions() {
    const container = document.getElementById("userPermissions");
    if (!container) return;
    const response = await fetch("/api/v1/settings/permissions/users", { headers: getAuthHeaders() });
    const users = await requireSuccessfulResponse(response, "Không tải được danh sách phân quyền.");
    const modules = {
        employees: "Nhân sự", documents: "Văn bản", tasks: "Công việc", meetings: "Cuộc họp",
        approvals: "Trình ký & Phê duyệt", document_archive: "Lưu trữ tài liệu",
        assistant: "Trợ lý AI", reports: "Báo cáo thống kê"
    };
    const actions = ["view", "add", "edit", "delete"];
    container.innerHTML = users.map(user => {
        if (user.role === "admin") return "";
        const permissions = user.permissions || {};
        return `<div class="border rounded p-3 mb-3">
            <strong>${escapeHtml(user.full_name)}</strong> <span class="text-xs text-slate-500">${escapeHtml(user.email)}</span>
            ${Object.entries(modules).map(([module, label]) =>
                `<div class="grid grid-cols-[140px_repeat(4,1fr)] gap-2 items-center text-xs mt-1">
                    <span>${label}</span>${actions.map(action =>
                        `<label><input type="checkbox" data-user="${user.id}" data-module="${module}" data-action="${action}"
                        ${permissions[module]?.includes(action) ? "checked" : ""}> ${action}</label>`
                    ).join("")}</div>`
            ).join("")}
            ${user.role !== "admin" ? `<button type="button" class="mt-2 text-xs text-indigo-700" onclick="saveUserPermissions('${user.id}')">Lưu quyền tài khoản</button>` : ""}
        </div>`;
    }).join("");
}

async function saveUserPermissions(userId) {
    const modules = [
        "employees", "documents", "tasks", "meetings", "approvals",
        "document_archive", "assistant", "reports"
    ];
    const permissions = Object.fromEntries(modules.map(module => [module, []]));
    for (const input of document.querySelectorAll(`[data-user="${userId}"][data-action]:checked`)) {
        permissions[input.dataset.module] ||= [];
        permissions[input.dataset.module].push(input.dataset.action);
    }
    const response = await fetch(`/api/v1/settings/permissions/users/${userId}`, {
        method: "PUT", headers: getAuthHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({ permissions })
    });
    const data = await requireSuccessfulResponse(response, "Không lưu được quyền tài khoản.");
    document.getElementById("settingsStatus").textContent = data.message;
}

function renderPermissionMatrix(permissions) {
    const labels = {
        employees: "Nhân sự", documents: "Văn bản", tasks: "Công việc", meetings: "Cuộc họp",
        approvals: "Trình ký & Phê duyệt", document_archive: "Lưu trữ tài liệu",
        assistant: "Trợ lý AI", reports: "Báo cáo thống kê"
    };
    document.getElementById("permissionMatrix").innerHTML = `
        <table class="w-full text-sm">
            <caption class="text-left font-semibold mb-2">Quyền truy cập phân hệ</caption>
            <thead><tr><th scope="col" class="text-left">Phân hệ</th><th scope="col">Quản lý</th><th scope="col">Nhân viên</th></tr></thead>
            <tbody>${Object.entries(labels).map(([module, label]) => `
                <tr><th scope="row" class="text-left font-normal py-1">${label}</th>
                ${["manager", "employee"].map(role => `<td class="text-center"><input type="checkbox"
                    data-role="${role}" value="${module}" aria-label="${label} cho ${role === "manager" ? "quản lý" : "nhân viên"}"
                    ${permissions[role]?.includes(module) ? "checked" : ""}></td>`).join("")}</tr>`).join("")}</tbody>
        </table>`;
}

async function loadAuditLogs() {
    const list = document.getElementById("auditLogList");
    if (!list) return;
    try {
        const response = await fetch("/api/v1/settings/audit?limit=100", { headers: getAuthHeaders() });
        const logs = await response.json();
        if (!response.ok) throw new Error(logs.detail || "Không tải được nhật ký.");
        list.innerHTML = logs.map(log =>
            `<div class="border-b border-slate-100 py-1">
                <strong>${escapeHtml(log.actor_name || "Hệ thống")}</strong>
                ${escapeHtml(log.action)} ${escapeHtml(log.entity_type)}
                <span class="text-slate-400">${escapeHtml(new Date(log.created_at).toLocaleString("vi-VN"))}</span>
            </div>`
        ).join("") || '<p class="text-slate-400">Chưa có nhật ký.</p>';
    } catch (error) {
        list.textContent = error.message;
    }
}

async function saveSettings() {
    const selectedLang = document.getElementById("cfgLanguage")?.value || currentLang;
    applyLanguage(selectedLang);

    if (dashboardUser?.role !== "admin") return;
    const status = document.getElementById("settingsStatus");
    const button = document.getElementById("saveSystemSettings");
    if (button.disabled) return;
    button.disabled = true;
    status.textContent = "Đang lưu cài đặt…";
    const permissions = {};
    for (const role of ["manager", "employee"]) {
        permissions[role] = Array.from(
            document.querySelectorAll(`#permissionMatrix input[data-role="${role}"]:checked`), input => input.value
        );
    }
    try {
        const res = await fetch("/api/v1/settings/", {
            method: "PUT", headers: getAuthHeaders({ "Content-Type": "application/json" }),
            body: JSON.stringify({
                organization_name: document.getElementById("cfgOrgName").value,
                language: selectedLang, theme: currentTheme,
                ai_auto_summarize: document.getElementById("cfgAiAuto").checked,
                require_two_step_approval: document.getElementById("cfgTwoStep").checked,
                permissions
            })
        });
        const data = await requireSuccessfulResponse(res, "Không lưu được cài đặt hệ thống.");
        status.textContent = data.message;
    } catch (error) {
        status.textContent = error.message;
    } finally {
        button.disabled = false;
    }
}
