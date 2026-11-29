import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";

export const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "Authorization, Content-Type",
  "Access-Control-Allow-Methods": "GET, POST, PUT, PATCH, DELETE",
};

// jsdom's XMLHttpRequest enforces CORS like a browser, so answer preflights.
export const server = setupServer(
  http.options("*", () => new HttpResponse(null, { status: 204, headers: CORS })),
);
