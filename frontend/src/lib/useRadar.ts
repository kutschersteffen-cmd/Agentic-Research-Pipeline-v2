import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";

/** One `GET /api/emerging-themes/radar` for every screen that draws the radar. */
export const useRadar = () => useQuery({ queryKey: ["emerging-themes", "radar"], queryFn: () => api.getEmergingThemesRadar() });
