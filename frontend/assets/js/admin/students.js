const ADMIN_API = `${API}/admin`;

let students = [];

async function loadStudents(){

try{

const res = await authFetch(`${ADMIN_API}/dashboard`);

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

tr.innerHTML=`

<td>
<input type="checkbox" data-id="${student.student_id}">
</td>

<td>${student.student_id}</td>

<td>${student.name}</td>

<td>${student.email}</td>

<td>${student.year}</td>

<td>
<span class="${student.active?'status-active':'status-inactive'}">
${student.active?'Active':'Inactive'}
</span>
</td>

<td>

<button class="btn-soft">
Edit
</button>

<button class="pill-btn toggle-btn"
data-id="${student.student_id}">
${student.active?'Deactivate':'Activate'}
</button>

</td>

`;

tbody.appendChild(tr);

});

document.getElementById("studentCount").innerText=students.length;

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
.addEventListener("submit",async(e)=>{

e.preventDefault();

const name = studentName.value;
const email = studentEmail.value;
const year = studentYear.value;

await authFetch(`${ADMIN_API}/create-student`,{

method:"POST",

headers:{
"Content-Type":"application/json"
},

body:JSON.stringify({
name,
email,
year
})

});

showToast("Student created");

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