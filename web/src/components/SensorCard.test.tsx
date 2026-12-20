import { it, expect } from "vitest";
import { render, screen } from "@testing-library/react";
import { symbols } from "./SensorCard";
it("조도는 태양 아이콘으로 표시한다", () => {
	const Sun = symbols.light;
	render(<Sun aria-label="조도" size={24} strokeWidth={1.8} />);
	expect(screen.getByLabelText("조도").getAttribute("stroke-width")).toBe(
		"1.8",
	);
});
