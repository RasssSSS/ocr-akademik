const form=document.getElementById("ocrForm"),fileInput=document.getElementById("document"),dropzone=document.getElementById("dropzone");
const previewWrap=document.getElementById("previewWrap"),preview=document.getElementById("preview"),errorBox=document.getElementById("errorBox");
const submitBtn=document.getElementById("submitBtn"),buttonText=document.getElementById("buttonText"),placeholder=document.getElementById("placeholder");
const resultContent=document.getElementById("resultContent"),resultText=document.getElementById("resultText");
let currentFilename="hasil-ocr", extractedFields={}, previewUrl=null;

function error(message){errorBox.textContent=message;errorBox.hidden=false}
function clearError(){errorBox.hidden=true;errorBox.textContent=""}
function sizeText(n){return n<1048576?(n/1024).toFixed(1)+" KB":(n/1048576).toFixed(2)+" MB"}
function assignFile(file){
  clearError();if(!file)return;
  const ext=file.name.split(".").pop().toLowerCase();
  if(!["png","jpg","jpeg","bmp","tif","tiff","pdf"].includes(ext)){error("Pilih file gambar atau PDF yang didukung.");return}
  if(file.size>25*1024*1024){error("Ukuran file maksimal 25 MB.");return}
  const dt=new DataTransfer();dt.items.add(file);fileInput.files=dt.files;
  document.getElementById("fileName").textContent=file.name;
  document.getElementById("fileSize").textContent=sizeText(file.size);
  document.getElementById("dropTitle").textContent="File siap diproses";
  document.getElementById("dropSubtitle").textContent="Pilih file lain dengan mengetuk area ini";
  const isPdf=ext==="pdf";
  if(previewUrl){URL.revokeObjectURL(previewUrl);previewUrl=null}
  if(isPdf){previewWrap.querySelector("img").hidden=true;previewWrap.querySelector(".preview-info").style.marginLeft="8px";document.getElementById("fileName").textContent="▤ "+file.name}
  else{previewWrap.querySelector("img").hidden=false;previewWrap.querySelector(".preview-info").style.marginLeft="0";previewUrl=URL.createObjectURL(file);preview.src=previewUrl}
  previewWrap.hidden=false;
}
fileInput.addEventListener("change",()=>assignFile(fileInput.files[0]));
document.getElementById("removeFile").addEventListener("click",()=>{
  fileInput.value="";previewWrap.hidden=true;document.getElementById("dropTitle").textContent="Pilih gambar atau PDF";
  document.getElementById("dropSubtitle").textContent="Klik untuk memilih atau tarik file ke sini";
  if(previewUrl)URL.revokeObjectURL(previewUrl);previewUrl=null;clearError();
});
["dragenter","dragover"].forEach(e=>dropzone.addEventListener(e,event=>{event.preventDefault();dropzone.classList.add("dragover")}));
["dragleave","drop"].forEach(e=>dropzone.addEventListener(e,event=>{event.preventDefault();dropzone.classList.remove("dragover")}));
dropzone.addEventListener("drop",e=>assignFile(e.dataTransfer.files[0]));

form.addEventListener("submit",async e=>{
  e.preventDefault();clearError();if(!fileInput.files.length){error("Pilih gambar atau PDF terlebih dahulu.");return}
  const body=new FormData(form);submitBtn.disabled=true;buttonText.textContent="Sedang memproses...";document.getElementById("resultTag").textContent="MEMPROSES";
  try{
    const response=await fetch("/api/ocr",{method:"POST",body}),data=await response.json();if(!response.ok)throw new Error(data.error||"OCR gagal.");
    resultText.value=data.text;currentFilename=data.filename.replace(/\.[^.]+$/,"")||"hasil-ocr";extractedFields=data.fields||{};
    document.getElementById("resultFile").textContent=data.filename;
    document.getElementById("resultStats").textContent=`${data.pages} halaman · ${data.words} kata · ${data.characters} karakter`;
    for(const key of ["NIM","Nama","IPK","Tanggal"])document.getElementById("field"+key).value=extractedFields[key]||"";
    placeholder.hidden=true;resultContent.hidden=false;document.getElementById("resultTag").textContent="SELESAI";
  }catch(err){document.getElementById("resultTag").textContent="GAGAL";error(err.message)}
  finally{submitBtn.disabled=false;buttonText.textContent="Mulai ekstraksi teks"}
});

document.getElementById("findBtn").addEventListener("click",()=>{
  const term=document.getElementById("searchInput").value;if(!term){error("Masukkan kata yang ingin dicari.");return}
  const text=resultText.value,needle=term.toLocaleLowerCase(),start=resultText.selectionEnd;
  let index=text.toLocaleLowerCase().indexOf(needle,start);
  if(index<0)index=text.toLocaleLowerCase().indexOf(needle,0);
  if(index<0){error("Kata tidak ditemukan.");return}
  clearError();resultText.focus();resultText.setSelectionRange(index,index+term.length);
});
document.getElementById("copyBtn").addEventListener("click",async()=>{
  try{await navigator.clipboard.writeText(resultText.value);document.getElementById("copyBtn").textContent="✓ Tersalin";setTimeout(()=>document.getElementById("copyBtn").textContent="▢ Salin",1400)}
  catch{resultText.select();document.execCommand("copy")}
});
document.getElementById("downloadBtn").addEventListener("click",async()=>{
  const format=document.getElementById("exportFormat").value;
  const fields={NIM:document.getElementById("fieldNIM").value,Nama:document.getElementById("fieldNama").value,IPK:document.getElementById("fieldIPK").value,Tanggal:document.getElementById("fieldTanggal").value};
  try{
    const response=await fetch("/api/export",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({text:resultText.value,filename:currentFilename,format,fields})});
    if(!response.ok){const data=await response.json();throw new Error(data.error||"Ekspor gagal")}
    const blob=await response.blob(),url=URL.createObjectURL(blob),a=document.createElement("a");
    a.href=url;a.download=`${currentFilename}-hasil-ocr.${format}`;a.click();URL.revokeObjectURL(url);
  }catch(err){error(err.message)}
});
