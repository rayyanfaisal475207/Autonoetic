import "@testing-library/jest-dom/vitest"; // the matchers' types
import * as matchers from "@testing-library/jest-dom/matchers";
import { cleanup, configure } from "@testing-library/react";
import { afterEach, expect } from "vitest";

// Register the DOM matchers in every test file. The side-effect import above runs once per
// worker process (Node caches it), so a file that gets a fresh ``expect`` in a reused worker
// would otherwise lose them ("Invalid Chai property: toBeInTheDocument").
expect.extend(matchers);

// findBy*/waitFor default to 1 s, which a loaded machine can exceed while React Query settles.
configure({ asyncUtilTimeout: 4000 });

afterEach(() => {
  cleanup();
});
