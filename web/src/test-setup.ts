import "@testing-library/jest-dom/vitest";

// jsdom has no scrolling; the pages scroll to the top when a step opens.
window.scrollTo = () => {};
