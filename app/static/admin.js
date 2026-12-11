const form = document.getElementById("upload");
const bar = form.querySelector("progress");
const statusText = document.getElementById("status");
const button = form.querySelector("button");

function send(url, file, onProgress) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("PUT", url);
    xhr.setRequestHeader("X-CSRF-Token", form.dataset.csrf);
    xhr.upload.onprogress = (e) => onProgress && onProgress((e.loaded / e.total) * 100);
    xhr.onload = () => {
      if (xhr.status === 200) return resolve(JSON.parse(xhr.responseText));
      const page = new DOMParser().parseFromString(xhr.responseText, "text/html");
      reject(new Error(page.querySelector(".card p")?.textContent || `Upload failed (${xhr.status})`));
    };
    xhr.onerror = () => reject(new Error("Upload failed. Check your connection."));
    xhr.send(file);
  });
}

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  const file = form.elements.file.files[0];
  const poster = form.elements.poster.files[0];
  const max = Number(form.dataset.max);
  if (file.size > max * 1024 * 1024) {
    statusText.textContent = `File is larger than ${max} MB.`;
    return;
  }
  button.disabled = true;
  bar.hidden = false;
  statusText.textContent = "Uploading…";
  try {
    const query = new URLSearchParams({
      filename: file.name,
      title: form.elements.title.value,
      genre: form.elements.genre.value,
      description: form.elements.description.value,
    });
    const { id } = await send(`/admin/upload?${query}`, file, (p) => (bar.value = p));
    if (poster) {
      try {
        await send(`/admin/poster/${id}?filename=${encodeURIComponent(poster.name)}`, poster);
      } catch (err) {
        alert(`The file was uploaded, but the poster failed: ${err.message}`);
      }
    }
    location.reload();
  } catch (err) {
    statusText.textContent = err.message;
    button.disabled = false;
    bar.hidden = true;
  }
});

document.querySelectorAll("form.delete").forEach((f) =>
  f.addEventListener("submit", (e) => confirm("Delete this item?") || e.preventDefault())
);
