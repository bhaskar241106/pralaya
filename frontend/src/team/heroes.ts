/** The PRALAYA-X hero team: original characters, one for each agent in the backend. */

export type Gear =
  | "conductor" | "shield" | "lens" | "wind" | "fin" | "drop" | "hardhat"
  | "racer" | "rescue" | "healer" | "bolt" | "explorer" | "rings";

export interface Hero {
  agentId: string;
  name: string;
  role: string;
  duty: string;
  suit: string;
  accent: string;
  skin: string;
  hair: string;
  cape?: boolean;
  gear: Gear;
}

export const HEROES: Record<string, Hero> = Object.fromEntries(
  (
    [
      { agentId: "security_intelligence_agent", name: "Kavach", role: "Security", duty: "Checks the report is genuine", suit: "#5b6b82", accent: "#f2b632", skin: "#b9784f", hair: "#20242c", gear: "shield" },
      { agentId: "central_orchestrator_agent", name: "Sutra", role: "Team leader", duty: "Picks who is needed", suit: "#1d3f8f", accent: "#ff8a1f", skin: "#a9683f", hair: "#1b1613", cape: true, gear: "conductor" },
      { agentId: "impact_analysis_agent", name: "Drishti", role: "Impact", duty: "Sees what fails next", suit: "#6b3fa0", accent: "#58e0d2", skin: "#c98a5e", hair: "#2a1a35", gear: "lens" },
      { agentId: "cyclone_intelligence_agent", name: "Vayu", role: "Cyclone", duty: "Wind and storms", suit: "#e9f2f8", accent: "#3fa9dc", skin: "#b9784f", hair: "#9fb8c9", gear: "wind" },
      { agentId: "coastal_intelligence_agent", name: "Samudra", role: "Coast", duty: "Tides and storm surge", suit: "#0b6f7d", accent: "#ff7d6b", skin: "#8f5937", hair: "#0c3c4a", gear: "fin" },
      { agentId: "water_resources_agent", name: "Neer", role: "Water", duty: "Canals, rivers, floods", suit: "#1f7fe0", accent: "#bfe6ff", skin: "#c98a5e", hair: "#1f7fe0", gear: "drop" },
      { agentId: "municipal_administration_agent", name: "Nagar", role: "City services", duty: "Drains and shelters", suit: "#e8792b", accent: "#f7d23e", skin: "#a9683f", hair: "#20242c", gear: "hardhat" },
      { agentId: "transport_and_roads_agent", name: "Marg", role: "Roads", duty: "Blocked roads, bridges", suit: "#30343d", accent: "#f7d23e", skin: "#b9784f", hair: "#20242c", gear: "racer" },
      { agentId: "home_and_public_safety_agent", name: "Rakshak", role: "Public safety", duty: "Police, fire, rescue", suit: "#c62f3b", accent: "#ffffff", skin: "#8f5937", hair: "#1b1613", cape: true, gear: "rescue" },
      { agentId: "health_intelligence_agent", name: "Sanjeevani", role: "Health", duty: "Hospitals, ambulances", suit: "#f4f7f5", accent: "#17a673", skin: "#c98a5e", hair: "#2b1a14", gear: "healer" },
      { agentId: "energy_intelligence_agent", name: "Vidyut", role: "Power", duty: "Electricity supply", suit: "#f5c518", accent: "#2b2f77", skin: "#a9683f", hair: "#fff2a8", gear: "bolt" },
      { agentId: "planning_and_validation_agent", name: "Yukti", role: "Planning", duty: "Safe routes, best option", suit: "#3d7a4c", accent: "#e7c79a", skin: "#b9784f", hair: "#33211a", gear: "explorer" },
      { agentId: "revenue_coordination_agent", name: "Sangam", role: "Coordination", duty: "One brief for officials", suit: "#a02c6b", accent: "#f2b632", skin: "#c98a5e", hair: "#1b1613", cape: true, gear: "rings" },
    ] as Hero[]
  ).map((h) => [h.agentId, h])
);

/** Order in which the backend runs them. */
export const PIPELINE = [
  {
    title: "Check",
    agents: ["security_intelligence_agent", "central_orchestrator_agent", "impact_analysis_agent"],
  },
  {
    title: "Assess",
    agents: [
      "cyclone_intelligence_agent", "coastal_intelligence_agent", "water_resources_agent",
      "municipal_administration_agent", "transport_and_roads_agent",
      "home_and_public_safety_agent", "health_intelligence_agent", "energy_intelligence_agent",
    ],
  },
  { title: "Plan", agents: ["planning_and_validation_agent", "revenue_coordination_agent"] },
];
