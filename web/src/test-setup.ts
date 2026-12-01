import "@testing-library/jest-dom/vitest";

// jsdom has no scrolling; the pages scroll to the top when a step opens, and to the place a
// button points at.
// Newer browsers return a promise from scrollTo; the stub does too, so that code which hands
// that promise to React by accident fails here as it would there.
window.scrollTo = (() => Promise.resolve()) as unknown as typeof window.scrollTo;
Element.prototype.scrollIntoView = () => {};
