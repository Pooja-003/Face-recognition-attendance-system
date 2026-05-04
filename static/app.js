const statDate = document.getElementById("stat-date");
const statTime = document.getElementById("stat-time");
const statPeriod = document.getElementById("stat-period");
const statPresent = document.getElementById("stat-present");
const statRunning = document.getElementById("stat-running");
const recognizedList = document.getElementById("recognized-list");
const periodTimingCards = document.querySelectorAll(".period-timing-card[data-period]");

function renderRecognized(names) {
  if (!recognizedList) {
    return;
  }

  recognizedList.innerHTML = "";
  if (!names || names.length === 0) {
    const li = document.createElement("li");
    li.className = "muted";
    li.textContent = "No recent recognitions";
    recognizedList.appendChild(li);
    return;
  }

  names.forEach((name) => {
    const li = document.createElement("li");
    li.textContent = name;
    recognizedList.appendChild(li);
  });
}

function renderActivePeriod(period) {
  if (!periodTimingCards || periodTimingCards.length === 0) {
    return;
  }

  periodTimingCards.forEach((card) => {
    const cardPeriod = Number(card.dataset.period);
    card.classList.toggle("active", Number(period) === cardPeriod);
  });
}

async function refreshStatus() {
  try {
    const res = await fetch("/api/status", { cache: "no-store" });
    const data = await res.json();

    if (!data.ok) {
      return;
    }

    if (statDate) statDate.textContent = data.date;
    if (statTime) statTime.textContent = data.time;
    if (statPeriod) statPeriod.textContent = data.period || "None";
    if (statPresent) statPresent.textContent = data.present_count;
    renderActivePeriod(data.period);

    if (statRunning) {
      statRunning.textContent = data.running ? "Running" : "Stopped";
      statRunning.classList.toggle("running", data.running);
      statRunning.classList.toggle("stopped", !data.running);
    }

    renderRecognized(data.recognized_recent || []);
  } catch (err) {
    console.error("Failed to fetch status", err);
  }
}

setInterval(refreshStatus, 2000);
refreshStatus();

// Initialize report date inputs with today's date
document.addEventListener("DOMContentLoaded", () => {
  const today = new Date();
  const yyyy = today.getFullYear();
  const mm = String(today.getMonth() + 1).padStart(2, "0");
  const dd = String(today.getDate()).padStart(2, "0");
  const todayStr = `${yyyy}-${mm}-${dd}`;

  const hourlyDateInput = document.getElementById("hourly-date");
  if (hourlyDateInput) hourlyDateInput.value = todayStr;

  const dailyDateInput = document.getElementById("daily-date");
  if (dailyDateInput) dailyDateInput.value = todayStr;

  const weeklyDateInput = document.getElementById("weekly-end-date");
  if (weeklyDateInput) weeklyDateInput.value = todayStr;
});

// Report generation functions
function generateHourlyReport(type) {
  const dateInput = document.getElementById("hourly-date");
  if (!dateInput || !dateInput.value) {
    alert("Please select a date.");
    return;
  }

  const date = dateInput.value;
  let url = `/report/hourly?date=${date}`;

  if (type === "single") {
    const periodNum = prompt("Enter period number (1-8):");
    if (!periodNum || isNaN(periodNum) || periodNum < 1 || periodNum > 8) {
      alert("Invalid period number. Please enter a number between 1 and 8.");
      return;
    }
    url += `&period=${periodNum}`;
  }

  window.location.href = url;
}

function generateDailyReport() {
  const dateInput = document.getElementById("daily-date");
  if (!dateInput || !dateInput.value) {
    alert("Please select a date.");
    return;
  }

  const date = dateInput.value;
  const url = `/report/daily?date=${date}`;
  window.location.href = url;
}

function generateWeeklyReport() {
  const dateInput = document.getElementById("weekly-end-date");
  if (!dateInput || !dateInput.value) {
    alert("Please select an end date.");
    return;
  }

  const endDate = dateInput.value;
  const url = `/report/weekly?end_date=${endDate}`;
  window.location.href = url;
}
