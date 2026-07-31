import React from "react";
import ReactDOM from "react-dom/client";
import {
  QueryClient,
  QueryClientProvider,
} from "@tanstack/react-query";
import { BrowserRouter } from "react-router-dom";

import { App } from "./App";
import { BackgroundTasksProvider } from "./lib/backgroundTasks";
import { I18nProvider } from "./lib/i18n";
import "./styles.css";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      refetchOnWindowFocus: false,
      retry: 1,
    },
    mutations: {
      retry: false,
    },
  },
});

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <QueryClientProvider client={queryClient}>
      <I18nProvider>
        <BackgroundTasksProvider>
          <BrowserRouter>
            <App />
          </BrowserRouter>
        </BackgroundTasksProvider>
      </I18nProvider>
    </QueryClientProvider>
  </React.StrictMode>,
);
