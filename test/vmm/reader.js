const token = crypto.randomUUID();
const rows = document.querySelector('pre').textContent.split('\n');
const main = document.querySelector('main');
const draft = document.querySelector('#draft');
const query = document.querySelector('#query');
draft.value = "review " + token;
query.oninput = () => {
  const matches = rows.filter(row => row.includes(query.value));
  main.replaceChildren(...matches.map(row => {
    const line = document.createElement('div');
    line.textContent = row;
    return line;
  }));
};
query.value = "omarchy";
query.oninput();
function state() {
  return [token, draft.value, main.childElementCount, !document.hidden];
}
async function interact() {
  for (const img of document.images) { await img.decode(); img.scrollIntoView(); }
  query.focus();
  query.value = "system";
  query.oninput();
  query.value = "omarchy";
  query.oninput();
  main.lastElementChild.scrollIntoView();
  await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
  return state();
}
