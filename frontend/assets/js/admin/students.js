// ================================
// GLOBAL STATE
// ================================

let students = [];
let STRUCTURE_LIST = [];
let STRUCTURE_TYPE = "year";


// ================================
// INIT
// ================================

function initStudentsPage() {

  initEvents();

  loadStructure();

  loadStudents();

}


// ================================
// LOAD STRUCTURE (Year / Semester)
// ================================

async function loadStructure(){

  try{

    const res = await authFetch(`${API}/admin/dashboard`);

    if(!res.ok) throw new Error();

    const data = await res.json();

    STRUCTURE_LIST = data.stats.years_sems || [];

    if(!STRUCTURE_LIST.length) return;

    STRUCTURE_TYPE = STRUCTURE_LIST[0].type;

    renderStructureOptions();

  }
  catch(err){

    console.error(err);

    showToast("Failed to load academic structure","error");

  }

}


// ================================
// RENDER STRUCTURE OPTIONS
// ================================

function renderStructureOptions(){

  const select = document.getElementById("studentYear");

  const filter = document.getElementById("yearFilter");

  const label = document.getElementById("structureLabel");

  const column = document.getElementById("structureColumn");


  if(!select || !filter) return;

  select.innerHTML="";
  filter.innerHTML=`<option value="all">All</option>`;


  label.innerText =
  STRUCTURE_TYPE==="semester"
  ? "Semester"
  : "Year";


  if(column){

    column.innerText =
    STRUCTURE_TYPE==="semester"
    ? "SEMESTER"
    : "YEAR";

  }


  STRUCTURE_LIST.forEach(item=>{

    select.innerHTML +=
    `<option value="${item.name}">
      ${item.name}
    </option>`;

    filter.innerHTML +=
    `<option value="${item.name}">
      ${item.name}
    </option>`;

  });

}


// ================================
// LOAD STUDENTS
// ================================

async function loadStudents(){

  try{

    const res = await authFetch(`${API}/admin/students`);

    if(!res.ok) throw new Error();

    const data = await res.json();

    students = data.students || [];

    renderStudents(students);

    document.getElementById("studentCount").innerText =
    `${students.length} Students`;

  }
  catch(err){

    console.error(err);

    showToast("Failed to load students","error");

  }

}


// ================================
// RENDER TABLE
// ================================

function renderStudents(list){

  const tbody =
  document.getElementById("studentsTableBody");

  if(!tbody) return;


  if(!list.length){

    tbody.innerHTML=
    `<tr>
      <td colspan="7" class="empty-state">
        No students found
      </td>
    </tr>`;

    return;

  }


  tbody.innerHTML =
  list.map(s=>`

    <tr>

      <td>
        <input type="checkbox"
        value="${s.user_id}">
      </td>

      <td>${s.user_id}</td>

      <td>${s.full_name}</td>

      <td>${s.email}</td>

      <td>${s.year_sem_name}</td>

      <td>
        <span class="
        ${s.is_active
          ? "status-active"
          : "status-inactive"}">

          ${s.is_active
            ? "Active"
            : "Inactive"}

        </span>
      </td>

      <td>

        <button onclick="editStudent('${s.user_id}')"
        class="btn-soft">
        Edit
        </button>

        <button onclick="toggleStudent('${s.user_id}')"
        class="btn-soft">

        ${s.is_active
          ? "Deactivate"
          : "Activate"}

        </button>

      </td>

    </tr>

  `).join("");

}


// ================================
// CREATE STUDENT
// ================================

document
.getElementById("addStudentForm")
?.addEventListener("submit", async(e)=>{

  e.preventDefault();


  try{

    const full_name =
    document.getElementById("studentName").value.trim();

    const email =
    document.getElementById("studentEmail").value.trim();

    const password =
    document.getElementById("studentPassword").value.trim();

    const year_sem_name =
    document.getElementById("studentYear").value;


    const res =
    await authFetch(`${API}/admin/create-student`,{

      method:"POST",

      headers:{
        "Content-Type":"application/json"
      },

      body:JSON.stringify({

        full_name,
        email,
        password,
        year_sem_name

      })

    });


    const data = await res.json();

    if(!res.ok)
    throw new Error(data.msg);


    showToast("Student created successfully");

    closeModal("addStudentModal");

    resetStudentForm();

    loadStudents();

  }
  catch(err){

    showToast(err.message,"error");

  }

});


// ================================
// RESET FORM (IMPORTANT FIX)
// ================================

function resetStudentForm(){

  document.getElementById("studentName").value="";

  document.getElementById("studentEmail").value="";

  document.getElementById("studentPassword").value="";

  document.getElementById("studentYear").selectedIndex=0;

}


// ================================
// MODAL OPEN EVENT
// ================================

function initEvents(){

  const btn =
  document.getElementById("btnAddStudent");

  if(!btn) return;


  btn.addEventListener("click",()=>{

    resetStudentForm();

    openModal("addStudentModal");

  });

}


// ================================
// SEARCH
// ================================

document
.getElementById("studentSearch")
?.addEventListener("input",(e)=>{

  const term =
  e.target.value.toLowerCase();

  const filtered =
  students.filter(s=>

    s.full_name.toLowerCase().includes(term)
    ||
    s.email.toLowerCase().includes(term)
    ||
    s.user_id.toLowerCase().includes(term)

  );

  renderStudents(filtered);

});


// ================================
// FILTER
// ================================

document
.getElementById("yearFilter")
?.addEventListener("change",(e)=>{

  const value = e.target.value;

  if(value==="all")
  renderStudents(students);

  else
  renderStudents(
  students.filter(s=>
  s.year_sem_name===value));

});


// ================================
// PASSWORD TOGGLE
// ================================

function togglePassword(){

  const input =
  document.getElementById("studentPassword");

  input.type =
  input.type==="password"
  ? "text"
  : "password";

}


// ================================
// TOGGLE ACTIVE
// ================================

async function toggleStudent(id){

  try{

    await authFetch(`${API}/admin/toggle-student`,{

      method:"PUT",

      headers:{
        "Content-Type":"application/json"
      },

      body:JSON.stringify({

        student_id:id

      })

    });

    showToast("Student updated");

    loadStudents();

  }
  catch{

    showToast("Failed","error");

  }

}