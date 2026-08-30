import React, { createContext, useContext, useState } from "react";
import type { Dataset } from "./api";

interface DatasetContextValue {
  dataset: Dataset | null;
  setDataset: (d: Dataset | null) => void;
}

const DatasetContext = createContext<DatasetContextValue>({ dataset: null, setDataset: () => {} });

export const DatasetProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [dataset, setDatasetState] = useState<Dataset | null>(() => {
    const cached = sessionStorage.getItem("active_dataset");
    return cached ? JSON.parse(cached) : null;
  });

  const setDataset = (d: Dataset | null) => {
    setDatasetState(d);
    if (d) sessionStorage.setItem("active_dataset", JSON.stringify(d));
    else sessionStorage.removeItem("active_dataset");
  };

  return <DatasetContext.Provider value={{ dataset, setDataset }}>{children}</DatasetContext.Provider>;
};

export const useDataset = () => useContext(DatasetContext);
