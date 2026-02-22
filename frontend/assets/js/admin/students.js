const ADMIN_API = `${API}/admin`;

let students = [];

async function loadStudents(){

try{

const res = await authFetch(`${ADMIN_API}/students`);

const data = await res.json();

students = data.students || [];

renderStudents();

}
catch{

showToast("Failed to load students","error");

}

}

function renderStudents(){

const tbody = document.querySelector("#studentsTable tbody");

tbody.innerHTML="";

students.forEach(student=>{

const tr = document.createElement("tr");

tr.innerHTML = `

<td>
<input type="checkbox" data-id="${student.user_id}">
</td>

<td>${student.user_id}</td>

<td>${student.full_name}</td>

<td>${student.email}</td>

<td>${student.year_sem_name || "-"}</td>

<td>
<span class="${student.is_active?'status-active':'status-inactive'}">
${student.is_active?'Active':'Inactive'}
</span>
</td>

<td>
<button class="pill-btn toggle-btn"
data-id="${student.user_id}">
${student.is_active?'Deactivate':'Activate'}
</button>
</td>

`;

tbody.appendChild(tr);

});

document.getElementById("studentCount").innerText = students.length;

}


document.addEventListener("click", async (e)=>{

if(e.target.classList.contains("toggle-btn")){

const id = e.target.dataset.id;

await authFetch(`${ADMIN_API}/toggle-student`,{
method:"PUT",
headers:{ "Content-Type":"application/json" },
body:JSON.stringify({ student_id:id })
});

loadStudents();
showToast("Status updated");

}

});

document.getElementById("selectAll")
.addEventListener("change",(e)=>{

document.querySelectorAll('input[data-id]')
.forEach(cb=>cb.checked=e.target.checked);

});

/* CREATE STUDENT */

document.getElementById("addStudentForm")
.addEventListener("submit", async(e)=>{

e.preventDefault();

const name = studentName.value;
const email = studentEmail.value;
const year = studentYear.value;

await authFetch(`${ADMIN_API}/create-student`,{
method:"POST",
headers:{ "Content-Type":"application/json" },
body:JSON.stringify({
full_name:name,
email:email,
password:"changeme123",
year_sem_name:year
})
});

showToast("Student created");

addStudentModal.classList.remove("open"); // FIX
addStudentForm.reset(); // FIX

loadStudents();

});

document.getElementById("btnPromote")
.addEventListener("click", async ()=>{

const selected = [
...document.querySelectorAll('input[data-id]:checked')
].map(cb=>cb.dataset.id);

if(selected.length===0){
showToast("No students selected","warning");
return;
}

await authFetch(`${ADMIN_API}/promote-students`,{
method:"POST",
headers:{ "Content-Type":"application/json" },
body:JSON.stringify({ ids:selected })
});

showToast("Students promoted successfully");
loadStudents();

});

document.addEventListener("DOMContentLoaded",()=>{

loadStudents();

});

// OPEN ADD STUDENT MODAL
const addStudentModal = document.getElementById("addStudentModal");
const addStudentForm = document.getElementById("addStudentForm");

document.getElementById("btnAddStudent")
.addEventListener("click", () => {

    addStudentModal.classList.add("open");

});


document.querySelectorAll("[data-close-modal]")
.forEach(btn => {

    btn.addEventListener("click", () => {

        addStudentModal.classList.remove("open");

        addStudentForm.reset(); // IMPORTANT FIX

    });

});