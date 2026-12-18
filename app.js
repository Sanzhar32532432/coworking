let currentDiscount = 0;
let appliedPromoCode = null;

function getAdminHeaders(extra = {}) {
    return {
        ...extra,
        'X-Admin-Password': sessionStorage.getItem('adminPassword') || ''
    };
}

function switchTab(tabId, btn) {
    document.querySelectorAll('.tab-content').forEach(el => el.classList.remove('active'));
    document.querySelectorAll('.tab-btn').forEach(el => el.classList.remove('active'));
    document.getElementById(tabId).classList.add('active');
    btn.classList.add('active');
    if (tabId === 'adminTab' && sessionStorage.getItem('adminPassword')) {
        document.getElementById('adminLoginCard').style.display = 'none';
        document.getElementById('adminDashboardContent').style.display = 'block';
        loadAdminData();
    }
}

async function loginAdmin() {
    const pwd = document.getElementById('adminPasswordInput').value;
    const errBox = document.getElementById('adminLoginError');
    const res = await fetch('/admin/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ password: pwd })
    });

    if (res.ok) {
        sessionStorage.setItem('adminPassword', pwd);
        errBox.style.display = 'none';
        document.getElementById('adminLoginCard').style.display = 'none';
        document.getElementById('adminDashboardContent').style.display = 'block';
        loadAdminData();
    } else {
        const data = await res.json();
        errBox.style.display = 'block';
        errBox.textContent = data.detail || 'Неверный пароль';
    }
}

function logoutAdmin() {
    sessionStorage.removeItem('adminPassword');
    document.getElementById('adminPasswordInput').value = '';
    document.getElementById('adminDashboardContent').style.display = 'none';
    document.getElementById('adminLoginCard').style.display = 'block';
}

async function init() {
    const cities = await (await fetch('/cities')).json();
    const cityOptions = cities.map(c => `<option value="${c.city_id}">${c.name}</option>`).join('');
    
    const citySelect = document.getElementById('citySelect');
    const adminCitySelect = document.getElementById('adminCitySelect');
    const aboveAvgCityFilter = document.getElementById('aboveAvgCityFilter');
    if (citySelect) citySelect.innerHTML = cityOptions;
    if (adminCitySelect) adminCitySelect.innerHTML = cityOptions;
    if (aboveAvgCityFilter) aboveAvgCityFilter.innerHTML = '<option value="">Все города</option>' + cityOptions;

    await loadOffices();

    const services = await (await fetch('/services')).json();
    const servicesList = document.getElementById('servicesList');
    if (servicesList) {
        servicesList.innerHTML = services.map(s => `
            <div class="service-item" style="display:flex; align-items:center; gap:10px; margin-bottom:6px;">
                <input type="checkbox" class="srv-check" value="${s.service_id}" data-price="${s.price}" onchange="calculateTotal()">
                <span style="flex:1;">${s.title} — <b>${s.price} ₸</b></span>
                <input type="number" class="srv-qty" min="1" max="50" value="1" style="width:60px;" onchange="calculateTotal()">
            </div>
        `).join('');
    }

    ['placeSelect', 'startTime', 'endTime'].forEach(id => {
        const el = document.getElementById(id);
        if (el) {
            el.addEventListener('change', () => {
                calculateTotal();
                checkAvailability();
            });
        }
    });

    calculateTotal();
    checkAvailability();
    loadMyBookings();
}

async function loadOffices() {
    const cityId = document.getElementById('citySelect').value;
    const offices = await (await fetch(`/offices?city_id=${cityId}`)).json();
    document.getElementById('officeSelect').innerHTML = offices
        .map(o => `<option value="${o.office_id}">${o.title} (${o.address} • ${o.working_hours || '24/7'})</option>`)
        .join('');
    await loadWorkplaces();
}

async function loadWorkplaces() {
    const officeId = document.getElementById('officeSelect').value;
    if (!officeId) return;
    const places = await (await fetch(`/offices/${officeId}/workplaces`)).json();
    document.getElementById('placeSelect').innerHTML = places
        .map(p => `<option value="${p.place_id}" data-price="${p.price_per_hour}">${p.place_number} — ${p.place_type} (${p.price_per_hour} ₸/час)</option>`)
        .join('');
    calculateTotal();
    checkAvailability();
}

async function checkAvailability() {
    const placeId = document.getElementById('placeSelect').value;
    const start = document.getElementById('startTime').value;
    const end = document.getElementById('endTime').value;
    const statusEl = document.getElementById('availabilityStatus');
    const submitBtn = document.getElementById('bookSubmitBtn');

    if (!placeId || !start || !end) return;

    try {
        const res = await fetch(`/workplaces/${placeId}/availability?start_time=${encodeURIComponent(start)}&end_time=${encodeURIComponent(end)}`);
        const data = await res.json();
        if (statusEl) {
            statusEl.textContent = data.message;
            statusEl.style.color = data.available ? '#16a34a' : '#dc2626';
        }
        if (submitBtn) submitBtn.disabled = !data.available;
    } catch (err) {
        console.error('Availability check failed:', err);
    }
}

async function applyPromo() {
    const codeInput = document.getElementById('promoCode');
    const promoMsg = document.getElementById('promoMessage');
    if (!codeInput || !codeInput.value.trim()) return;

    const res = await fetch(`/validate-promo?code=${encodeURIComponent(codeInput.value.trim())}`);
    const data = await res.json();

    if (data.valid) {
        currentDiscount = data.discount;
        appliedPromoCode = codeInput.value.trim().toUpperCase();
        if (promoMsg) {
            promoMsg.textContent = data.message;
            promoMsg.style.color = '#16a34a';
        }
    } else {
        currentDiscount = 0;
        appliedPromoCode = null;
        if (promoMsg) {
            promoMsg.textContent = data.message;
            promoMsg.style.color = '#dc2626';
        }
    }
    calculateTotal();
}

function calculateTotal() {
    const placeSelect = document.getElementById('placeSelect');
    const opt = placeSelect.options[placeSelect.selectedIndex];
    const rate = opt ? parseFloat(opt.dataset.price || 0) : 0;
    const start = new Date(document.getElementById('startTime').value);
    const end = new Date(document.getElementById('endTime').value);
    const hours = Math.max(0, (end - start) / 3600000);

    let total = rate * hours;

    document.querySelectorAll('#servicesList .service-item').forEach(row => {
        const cb = row.querySelector('.srv-check');
        const qtyInput = row.querySelector('.srv-qty');
        if (cb && cb.checked) {
            const qty = Math.max(1, parseInt(qtyInput?.value || 1));
            total += parseFloat(cb.dataset.price || 0) * qty;
        }
    });

    if (currentDiscount > 0) {
        total = total * (1 - currentDiscount);
    }

    const discountNote = currentDiscount > 0 ? ` (с учётом скидки ${Math.round(currentDiscount * 100)}%)` : '';
    document.getElementById('totalDisplay').textContent = `Итого к оплате: ${total.toFixed(2)} ₸${discountNote}`;
}

async function submitBooking() {
    const alertBox = document.getElementById('alertBox');
    const services = [];

    document.querySelectorAll('#servicesList .service-item').forEach(row => {
        const cb = row.querySelector('.srv-check');
        const qtyInput = row.querySelector('.srv-qty');
        if (cb && cb.checked) {
            services.push({
                service_id: parseInt(cb.value),
                quantity: Math.max(1, parseInt(qtyInput?.value || 1))
            });
        }
    });

    const emailVal = document.getElementById('email').value;
    const res = await fetch('/book-and-pay', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            full_name: document.getElementById('fullName').value,
            phone: document.getElementById('phone').value,
            email: emailVal,
            place_id: parseInt(document.getElementById('placeSelect').value),
            start_time: document.getElementById('startTime').value,
            end_time: document.getElementById('endTime').value,
            payment_method: document.getElementById('paymentMethod').value,
            promo_code: appliedPromoCode,
            services
        })
    });

    const data = await res.json();
    alertBox.style.display = 'block';
    if (res.ok) {
        alertBox.className = 'alert success';
        alertBox.textContent = `${data.message} Номер брони: #${data.booking_id}. Итого оплачено: ${data.total_paid} ₸`;
        document.getElementById('searchEmail').value = emailVal;
        loadMyBookings();
        checkAvailability();
    } else {
        alertBox.className = 'alert error';
        alertBox.textContent = data.detail || 'Ошибка при оформлении';
    }
}

async function loadMyBookings() {
    const email = document.getElementById('searchEmail').value;
    if (!email) return;
    const bookings = await (await fetch(`/my-bookings?email=${encodeURIComponent(email)}`)).json();
    document.getElementById('myBookingsList').innerHTML = bookings.length ? bookings.map(b => `
        <div class="booking-card">
            <div>
                <b>#${b.booking_id} — ${b.office}</b> | ${b.place}<br>
                <small>${b.start_time} – ${b.end_time} | Оплачено: <b>${b.amount} ₸</b></small>
                <span class="badge ${b.status}">${b.status}</span>
            </div>
            ${b.status !== 'cancelled' ? `<button class="btn-cancel" onclick="cancelBooking(${b.booking_id})">Отменить</button>` : ''}
        </div>
    </div>
    `).join('') : '<p style="color:#6b7280; font-size:14px;">Бронирований пока нет.</p>';
}
        async function cancelBooking(id) {
    await fetch(`/bookings/${id}/cancel`, { method: 'PATCH' });
    loadMyBookings();
    checkAvailability();
    if (document.getElementById('adminTab').classList.contains('active')) {
        loadAdminBookings();
        loadAdminData();
    }
}

// ==================== ADMIN FUNCTIONS ====================

async function loadAdminData() {
    const allOffices = await (await fetch('/offices')).json();
    document.getElementById('adminOfficeSelect').innerHTML = allOffices
        .map(o => `<option value="${o.office_id}">${o.title}</option>`)
        .join('');

    const repRes = await fetch('/admin/reports', { headers: getAdminHeaders() });
    if (repRes.status === 401) return logoutAdmin();
    const reports = await repRes.json();

    document.getElementById('officeReportBody').innerHTML = reports.offices
        .map(o => `<tr><td>${o.title}</td><td>${o.city}</td><td>${o.bookings}</td><td><b>${o.revenue.toFixed(2)} ₸</b></td></tr>`)
        .join('');
    document.getElementById('serviceReportBody').innerHTML = reports.services
        .map(s => `<tr><td>${s.title}</td><td>${s.orders}</td><td><b>${s.revenue.toFixed(2)} ₸</b></td></tr>`)
        .join('');

    await loadPartitionPayments();
    await loadAboveAvgBookings();
    await loadAdminBookings();
    await loadAdminPromos();
}

async function refreshAnalytics() {
    const res = await fetch('/admin/reports/refresh', {
        method: 'POST',
        headers: getAdminHeaders()
    });
    if (res.status === 401) return logoutAdmin();
    const data = await res.json();
    showAdminAlert(res.ok ? data.message : (data.detail || 'Ошибка обновления'), !res.ok);
    if (res.ok) {
        await loadAdminData();
    }
}

async function loadPartitionPayments() {
    const val = document.getElementById('paymentPartitionFilter')?.value || '2026-12-01|2027-01-01';
    const [startDate, endDate] = val.split('|');
    const tbody = document.getElementById('partitionPaymentsBody');
    if (!tbody) return;

    const res = await fetch(`/admin/payments-by-period?start_date=${startDate}&end_date=${endDate}`, {
        headers: getAdminHeaders()
    });
    if (!res.ok) return;
    const rows = await res.json();

    tbody.innerHTML = rows.length
        ? rows.map(r => `
            <tr>
                <td>#${r.payment_id}</td>
                <td>#${r.booking_id}</td>
                <td>${r.client_name}</td>
                <td>${r.payment_date}</td>
                <td>${r.payment_method}</td>
                <td><b>${r.amount.toFixed(2)} ₸</b></td>
            </tr>
        `).join('')
        : '<tr><td colspan="6" style="color:#6b7280;">В выбранной партиции платежей пока нет</td></tr>';
}

async function loadAboveAvgBookings() {
    const cityId = document.getElementById('aboveAvgCityFilter')?.value || '';
    const url = cityId
        ? `/admin/above-average-bookings?city_id=${encodeURIComponent(cityId)}`
        : '/admin/above-average-bookings';

    const res = await fetch(url, { headers: getAdminHeaders() });
    if (!res.ok) return;
    const rows = await res.json();

    const tbody = document.getElementById('aboveAvgBody');
    if (!tbody) return;

    tbody.innerHTML = rows.length
        ? rows.map(r => `
            <tr>
                <td>#${r.booking_id}</td>
                <td>${r.client_name}</td>
                <td>${r.city} — ${r.office}</td>
                <td>${r.place}</td>
                <td><b>${r.amount.toFixed(2)} ₸</b></td>
                <td>${r.avg_check.toFixed(2)} ₸</td>
            </tr>
        `).join('')
        : '<tr><td colspan="6" style="color:#6b7280;">Нет броней выше среднего чека</td></tr>';
}

async function loadAdminBookings() {
    const statusFilter = document.getElementById('adminStatusFilter')?.value || 'all';
    const tbody = document.getElementById('adminBookingsBody');
    if (!tbody) return;

    const bookings = await (await fetch(`/admin/bookings?status=${statusFilter}`, {
        headers: getAdminHeaders()
    })).json();

    tbody.innerHTML = bookings.map(b => `
        <tr>
            <td>#${b.booking_id}</td>
            <td>${b.client_name}<br><small>${b.client_email}</small></td>
            <td>${b.office} — ${b.place}</td>
            <td>${b.time_range}</td>
            <td><b>${b.amount.toFixed(2)} ₸</b> (${b.payment_method})</td>
            <td><span class="badge ${b.status}">${b.status}</span></td>
            <td>
                ${b.status !== 'cancelled'
                    ? `<button class="btn-cancel" onclick="cancelBooking(${b.booking_id})">Отменить</button>`
                    : '-'}
            </td>
        </tr>
    `).join('');
}

async function loadAdminPromos() {
    const tbody = document.getElementById('adminPromosBody');
    if (!tbody) return;

    const promos = await (await fetch('/admin/promos', {
        headers: getAdminHeaders()
    })).json();

    tbody.innerHTML = promos.map(p => `
        <tr>
            <td><b>${p.code}</b></td>
            <td>${p.discount_percent}%</td>
            <td>${p.is_active ? 'Активен' : 'Отключён'}</td>
            <td>
                <button onclick="togglePromo(${p.promo_id})">
                    ${p.is_active ? 'Отключить' : 'Включить'}
                </button>
            </td>
        </tr>
    `).join('');
}

async function addPromo() {
    const code = document.getElementById('newPromoCode').value;
    const discount = parseInt(document.getElementById('newPromoDiscount').value);
    const res = await fetch('/admin/promos', {
        method: 'POST',
        headers: getAdminHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify({ code, discount_percent: discount })
    });
    const data = await res.json();
    showAdminAlert(res.ok ? data.message : data.detail, !res.ok);
    if (res.ok) loadAdminPromos();
}

async function togglePromo(promoId) {
    const res = await fetch(`/admin/promos/${promoId}/toggle`, {
        method: 'PATCH',
        headers: getAdminHeaders()
    });
    const data = await res.json();
    showAdminAlert(data.message);
    loadAdminPromos();
}

async function addOffice() {
    const res = await fetch('/admin/offices', {
        method: 'POST',
        headers: getAdminHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify({
            city_id: parseInt(document.getElementById('adminCitySelect').value),
            title: document.getElementById('newOfficeTitle').value,
            address: document.getElementById('newOfficeAddress').value,
            working_hours: document.getElementById('newOfficeHours').value
        })
    });
    const data = await res.json();
    showAdminAlert(res.ok ? data.message : data.detail, !res.ok);
    if (res.ok) {
        loadAdminData();
        loadOffices();
    }
}

async function addWorkplace() {
    const res = await fetch('/admin/workplaces', {
        method: 'POST',
        headers: getAdminHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify({
            office_id: parseInt(document.getElementById('adminOfficeSelect').value),
            place_number: document.getElementById('newPlaceNumber').value,
            place_type: document.getElementById('newPlaceType').value,
            price_per_hour: parseFloat(document.getElementById('newPlacePrice').value)
        })
    });
    const data = await res.json();
    showAdminAlert(res.ok ? data.message : data.detail, !res.ok);
    if (res.ok) loadWorkplaces();
}

function showAdminAlert(msg, isError = false) {
    const el = document.getElementById('adminAlert');
    el.style.display = 'block';
    el.className = isError ? 'alert error' : 'alert success';
    el.textContent = msg;
}

init();