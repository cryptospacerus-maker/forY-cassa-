const items = document.querySelector('#items');
const catalog = [
  { name: 'pencil', category: 'office' },
  { name: 'paper', category: 'office' },
  { name: 'cup', category: 'kitchen' },
];
const categories = new Set(['all', 'office', 'kitchen', 'outdoor']);

let empty = document.querySelector('#empty');
if (!empty) {
  empty = document.createElement('p');
  empty.id = 'empty';
  items.after(empty);
}
empty.setAttribute('role', 'status');

function render(category) {
  const visibleItems = catalog.filter((item) => category === 'all' || item.category === category);
  const rows = visibleItems.map(({ name }) => {
    if (items.tagName === 'TBODY') {
      const row = document.createElement('tr');
      row.insertCell().textContent = name;
      return row;
    }

    const row = document.createElement('li');
    row.textContent = name;
    return row;
  });

  items.replaceChildren(...rows);
  empty.hidden = rows.length > 0;
  empty.textContent = empty.hidden ? '' : 'No items';
}

function selectCategory(value) {
  const category = value.trim().toLowerCase();
  if (categories.has(category)) {
    render(category);
  }
}

document.addEventListener('click', (event) => {
  const control = event.target.closest('button, [data-category]');
  if (control && !control.matches('select, option, input')) {
    selectCategory(control.dataset.category || control.value || control.textContent);
  }
});

document.addEventListener('change', (event) => {
  const control = event.target;
  if (control.matches('select, input[type="radio"]')) {
    selectCategory(control.dataset.category || control.value);
  }
});

render('all');
