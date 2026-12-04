function switchTab(tabId, btn) {
    document.querySelectorAll('.tab-content').forEach(el => el.classList.remove('active'));
    document.querySelectorAll('.tab-btn').forEach(el => el.classList.remove('active'));
    document.getElementById(tabId).classList.add('active');
    btn.classList.add('active');
    if (tabId === 'adminTab') loadAdminData();
}

async function init() {
    const cities = await (await fetch('/cities')).json();
    const cityOptions = cities.map(c => `<option value="${c.city_id}">${c.name}</option>`).join('');
    document.getElementById('citySelect').innerHTML = cityOptions;
    document.getElementById('adminCitySelect').innerHTML = cityOptions;
    await loadOffices();

    const services = await (await fetch('/services')).json();
    document.getElementById('servicesList').innerHTML = services.map(s => `
        <div class="service-item">
            <input type="checkbox" value="${s.service_id}" data-price="${s.price}" onchange="calculateTotal()">
            <span>${s.title} — <b>${s.price} ₸</b></span>
        </div>
    `).join('');
    calculateTotal();
    loadMyBookings();
}

async function loadOffices() {
    const cityId = document.getElementById('citySelect').value;
    const offices = await (await fetch(`/offices?city_id=${cityId}`)).json();
    document.getElementById('officeSelect').innerHTML = offices.map(o => `<option value="${o.office_id}">${o.title} (${o.address})</option>`).join('');
    await loadWorkplaces();
}

async function loadWorkplaces() {
    const officeId = document.getElementById('officeSelect').value;
    if (!officeId) return;
    const places = await (await fetch(`/offices/${officeId}/workplaces`)).json();
    document.getElementById('placeSelect').innerHTML = places.map(p => `<option value="${p.place_id}" data-price="${p.price_per_hour}">${p.place_number} — ${p.place_type} (${p.price_per_hour} ₸/час)</option>`).join('');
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
    document.querySelectorAll('#servicesList input:checked').forEach(cb => total += parseFloat(cb.dataset.price || 0));
    document.getElementById('totalDisplay').textContent = `Итого к оплате: ${total.toFixed(2)} ₸`;
}

async function submitBooking() {
    const alertBox = document.getElementById('alertBox');
    const services = Array.from(document.querySelectorAll('#servicesList input:checked')).map(cb => ({ service_id: parseInt(cb.value), quantity: 1 }));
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
    `).join('') : '<p style="color:#6b7280; font-size:14px;">Бронирований пока нет.</p>';
}

async function cancelBooking(id) {
    await fetch(`/bookings/${id}/cancel`, { method: 'PATCH' });
    loadMyBookings();
}

async function loadAdminData() {
    const allOffices = await (await fetch('/offices')).json();
    document.getElementById('adminOfficeSelect').innerHTML = allOffices.map(o => `<option value="${o.office_id}">${o.title}</option>`).join('');
    const reports = await (await fetch('/admin/reports')).json();
    document.getElementById('officeReportBody').innerHTML = reports.offices.map(o => `<tr><td>${o.title}</td><td>${o.city}</td><td>${o.bookings}</td><td><b>${o.revenue.toFixed(2)} ₸</b></td></tr>`).join('');
    document.getElementById('serviceReportBody').innerHTML = reports.services.map(s => `<tr><td>${s.title}</td><td>${s.orders}</td><td><b>${s.revenue.toFixed(2)} ₸</b></td></tr>`).join('');
}

async function addOffice() {
    const res = await fetch('/admin/offices', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            city_id: parseInt(document.getElementById('adminCitySelect').value),
            title: document.getElementById('newOfficeTitle').value,
            address: document.getElementById('newOfficeAddress').value,
            working_hours: document.getElementById('newOfficeHours').value
        })
    });
    const data = await res.json();
    showAdminAlert(data.message);
    loadAdminData();
    loadOffices();
}

async function addWorkplace() {
    const res = await fetch('/admin/workplaces', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            office_id: parseInt(document.getElementById('adminOfficeSelect').value),
            place_number: document.getElementById('newPlaceNumber').value,
            place_type: document.getElementById('newPlaceType').value,
            price_per_hour: parseFloat(document.getElementById('newPlacePrice').value)
        })
    });
    const data = await res.json();
    showAdminAlert(data.message);
    loadWorkplaces();
}

function showAdminAlert(msg) {
    const el = document.getElementById('adminAlert');
    el.style.display = 'block';
    el.className = 'alert success';
    el.textContent = msg;
}

init();