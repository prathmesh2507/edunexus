let attendanceChart;
let entityChart;



function getThemeColors() {
  const styles = getComputedStyle(document.documentElement);

  return {
    text: styles.getPropertyValue("--text"),
    muted: styles.getPropertyValue("--text-muted"),
    border: styles.getPropertyValue("--border-subtle"),
  };
}

async function loadDashboard() {

  try {

    const res = await authFetch(`${API}/admin/dashboard`);

    if (!res.ok) throw new Error();

    const data = await res.json();

    localStorage.setItem("department_key", data.stats.department_key);
    localStorage.setItem("department_name", data.stats.department_name);


    renderStats(data.stats);
    renderYears(data.stats.years_sems);

    renderCharts(data.stats);

  } catch {

    showToast("Failed to load dashboard", "error");

  }

}

function renderStats(stats) {

  const grid = document.getElementById("statsGrid");

  // 🔥 Show department in header
  const deptLabel = document.getElementById("departmentLabel");
  if (deptLabel) {
    deptLabel.innerText = `Department: ${stats.department_key}`;
  }

  grid.innerHTML = `
    <div class="card stat-card">
      <div class="stat-label">Students</div>
      <div class="stat-value">${stats.total_students}</div>
    </div>

    <div class="card stat-card">
      <div class="stat-label">Teachers</div>
      <div class="stat-value">${stats.total_teachers}</div>
    </div>

    <div class="card stat-card">
      <div class="stat-label">Courses</div>
      <div class="stat-value">${stats.total_courses}</div>
    </div>

    <div class="card stat-card">
      <div class="stat-label">Pending Requests</div>
      <div class="stat-value">${stats.pending_requests}</div>
    </div>

    <div class="card stat-card">
      <div class="stat-label">Attendance Avg</div>
      <div class="stat-value">${stats.attendance_avg ?? "--"}%</div>
    </div>
  `;
}

function renderYears(years) {

  const table = document.getElementById("yearsTable");

  table.replaceChildren();

  years.forEach(y => {

    table.insertAdjacentHTML("beforeend", `
      <tr>
        <td>${y.name}</td>
        <td>${y.type}</td>
        <td>${y.start_month}</td>
        <td>${y.end_month}</td>
      </tr>
    `);

  });

}

function renderCharts(stats) {

  const theme = getThemeColors();

  if(attendanceChart) attendanceChart.destroy();

  attendanceChart = new Chart(

    document.getElementById("attendanceChart"),

    {
      type:"doughnut",

      data:{
        labels:["Attendance","Remaining"],

        datasets:[{

          data:[
            stats.attendance_avg ?? 0,
            100 - (stats.attendance_avg ?? 0)
          ],

          backgroundColor:["#d8b877","#2c2c2c"]

        }]
      },

      options:{
        plugins:{
          legend:{labels:{color:theme.text}}
        }
      }

    }

  );

  if(entityChart) entityChart.destroy();

  entityChart = new Chart(

    document.getElementById("entityChart"),

    {
      type:"bar",

      data:{
        labels:["Students","Teachers","Courses"],

        datasets:[{

          data:[
            stats.total_students,
            stats.total_teachers,
            stats.total_courses
          ],

          backgroundColor:"#d8b877"

        }]
      },

      options:{
        plugins:{
          legend:{display:false}
        },
        scales:{
          x:{ticks:{color:theme.text}},
          y:{ticks:{color:theme.text}}
        }
      }

    }

  );

}

async function init() {

  AppLayout.initLayout({
    onThemeChange: renderCharts
  });

  await loadProfile();

  await loadDashboard();

}

document.addEventListener("DOMContentLoaded", init);

