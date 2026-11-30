--[[
	Hauler Studio plugin
	Export: scans the place for asset IDs and writes them to ServerStorage.HaulerExport
	Apply:  reads ServerStorage.HaulerMapping (paste mapping.json into its Source)
	        and swaps every old ID for the new one.
	Install: save this file as a local plugin (right-click in Explorer > Save as Local Plugin).
]]

local ServerStorage = game:GetService("ServerStorage")
local HttpService = game:GetService("HttpService")
local ChangeHistoryService = game:GetService("ChangeHistoryService")
local Selection = game:GetService("Selection")

-- class, property, kind
local TARGETS = {
	{ "Animation", "AnimationId", "Animation" },
	{ "Sound", "SoundId", "Audio" },
	{ "Decal", "Texture", "Image" },
	{ "Texture", "Texture", "Image" },
	{ "ImageLabel", "Image", "Image" },
	{ "ImageButton", "Image", "Image" },
	{ "MeshPart", "MeshId", "Mesh" },
	{ "MeshPart", "TextureID", "Image" },
	{ "SpecialMesh", "MeshId", "Mesh" },
	{ "SpecialMesh", "TextureId", "Image" },
	{ "Shirt", "ShirtTemplate", "Image" },
	{ "Pants", "PantsTemplate", "Image" },
	{ "ShirtGraphic", "Graphic", "Image" },
}

local function extractId(s)
	if type(s) ~= "string" then return nil end
	return s:match("rbxassetid://(%d+)") or s:match("[?&]id=(%d+)") or s:match("^(%d+)$")
end

local function isScript(inst)
	return inst:IsA("LuaSourceContainer")
end

local function getOrCreateScript(name)
	local s = ServerStorage:FindFirstChild(name)
	if not s then
		s = Instance.new("Script")
		s.Name = name
		s.Enabled = false
		s.Parent = ServerStorage
	end
	return s
end

local function exportIds()
	local found, order = {}, {}
	local function add(id, kind)
		if not found[id] then
			found[id] = kind
			table.insert(order, id)
		end
	end

	for _, inst in ipairs(game:GetDescendants()) do
		for _, t in ipairs(TARGETS) do
			if inst:IsA(t[1]) then
				local ok, value = pcall(function() return inst[t[2]] end)
				local id = ok and extractId(value)
				if id then add(id, t[3]) end
			end
		end
		if isScript(inst) and inst.Name ~= "HaulerExport" and inst.Name ~= "HaulerMapping" then
			local ok, src = pcall(function() return inst.Source end)
			if ok and type(src) == "string" then
				for id in src:gmatch("rbxassetid://(%d+)") do add(id, "Unknown") end
			end
		end
	end

	local list = {}
	for _, id in ipairs(order) do
		table.insert(list, { id = id, kind = found[id] })
	end

	local out = getOrCreateScript("HaulerExport")
	out.Source = HttpService:JSONEncode({ assets = list })
	Selection:Set({ out })
	print(("[Hauler] Found %d unique asset IDs. Copy the Source of ServerStorage.HaulerExport into ids.json."):format(#list))
end

local function applyMapping()
	local holder = ServerStorage:FindFirstChild("HaulerMapping")
	if not holder then
		holder = getOrCreateScript("HaulerMapping")
		holder.Source = "{}"
		Selection:Set({ holder })
		warn("[Hauler] Created ServerStorage.HaulerMapping. Paste mapping.json into its Source, then press Apply again.")
		return
	end

	local ok, mapping = pcall(function() return HttpService:JSONDecode(holder.Source) end)
	if not ok or type(mapping) ~= "table" then
		warn("[Hauler] HaulerMapping doesn't contain valid JSON.")
		return
	end

	local recording = ChangeHistoryService:TryBeginRecording("Hauler apply mapping")
	local changed = 0

	for _, inst in ipairs(game:GetDescendants()) do
		for _, t in ipairs(TARGETS) do
			if inst:IsA(t[1]) then
				local ok2, value = pcall(function() return inst[t[2]] end)
				local id = ok2 and extractId(value)
				if id and mapping[id] then
					local set = pcall(function() inst[t[2]] = "rbxassetid://" .. mapping[id] end)
					if set then changed += 1 end
				end
			end
		end
		if isScript(inst) and inst.Name ~= "HaulerExport" and inst.Name ~= "HaulerMapping" then
			local ok3, src = pcall(function() return inst.Source end)
			if ok3 and type(src) == "string" then
				local count = 0
				local newSrc = src:gsub("rbxassetid://(%d+)", function(id)
					if mapping[id] then
						count += 1
						return "rbxassetid://" .. mapping[id]
					end
				end)
				if count > 0 then
					inst.Source = newSrc
					changed += count
				end
			end
		end
	end

	if recording then
		ChangeHistoryService:FinishRecording(recording, Enum.FinishRecordingOperation.Commit)
	end
	print(("[Hauler] Replaced %d references. Ctrl+Z undoes it."):format(changed))
end

local toolbar = plugin:CreateToolbar("Hauler")
toolbar:CreateButton("Export", "Scan this place for asset IDs", "").Click:Connect(exportIds)
toolbar:CreateButton("Apply", "Apply mapping.json to this place", "").Click:Connect(applyMapping)
