const paths = {
  search: 'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6',
  chat: 'M4 5h16v11H9l-5 4V5Z',
  overview: 'M4 4h7v7H4zM15 4h5v5h-5zM4 15h5v5H4zM13 13h7v7h-7z',
  workstations: 'M3 4h18v12H3zM8 20h8M12 16v4',
  criteria: 'M4 6h16M4 12h16M4 18h16M8 3v6M16 9v6M10 15v6',
  waves: 'M4 5h5v4H4zM15 10h5v4h-5zM4 16h5v4H4zM9 7h3v5h3M9 18h3v-6',
  report: 'M6 3h9l4 4v14H6zM15 3v5h4M9 12h7M9 16h7',
  builder: 'M5 3h14v18H5zM9 7h6M9 17h6M12 11v2',
  ml: 'M4 19V5M4 19h16M7 15l4-5 4 2 5-7',
  rules: 'M5 4h14v16H5zM9 8h6M9 12h6M9 16h3',
  admin: 'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM4 21v-2a6 6 0 0 1 6-5h4a6 6 0 0 1 6 5v2',
  arrow: 'M5 12h14M13 6l6 6-6 6',
  plus: 'M12 5v14M5 12h14',
  upload: 'M12 16V4M7 9l5-5 5 5M4 16v4h16v-4',
  send: 'M12 20V4M5 11l7-7 7 7',
  stop: 'M7 7h10v10H7z',
  panelRight: 'M3 5h18v14H3zM15 5v14',
  chevron: 'm6 9 6 6 6-6',
  menu: 'M4 6h16M4 12h16M4 18h16',
  close: 'M6 6l12 12M18 6 6 18',
  paperclip: 'M20.5 11.5 12 20a6 6 0 0 1-8.5-8.5L13 2a4 4 0 0 1 5.66 5.66l-9.5 9.5a2 2 0 0 1-2.83-2.83L15 5.66',
  file: 'M6 3h9l4 4v14H6zM15 3v5h4',
  check: 'M5 12l4 4L19 6',
};
export default function Icon({ name, ...props }) {
  return <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" {...props}><path d={paths[name] || paths.overview}/></svg>;
}
