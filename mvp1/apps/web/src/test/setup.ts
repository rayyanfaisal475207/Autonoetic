import "@testing-library/jest-dom/vitest";
import { cleanup, configure } from "@testing-library/react";
import { afterEach } from "vitest";

// findBy*/waitFor default to 1 s, which a loaded machine can exceed while React Query settles.
configure({ asyncUtilTimeout: 4000 });

afterEach(() => {
  cleanup();
});
