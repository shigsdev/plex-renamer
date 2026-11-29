/* Marks a tool page that is shown inside a tab of the home page, so CSS can
   hide its own "← Home" link row. Loaded in <head> to avoid a flash. */
if (window.self !== window.top) document.documentElement.classList.add("embedded");
