--[[
	Hauler Studio plugin
	Open the Hauler panel from the Plugins tab.
	  Connection: paste the token from the Hauler app (once).
	  Send:       scans this place and sends the asset IDs to the app, which uploads them.
	  Apply:      when the app finishes, the new IDs are swapped in automatically.
	No app? Use "Manual mode" at the bottom to copy IDs out and paste a mapping back in.
	Install: use the Hauler app's "install plugin" button.
]]

local ServerStorage = game:GetService("ServerStorage")
local HttpService = game:GetService("HttpService")
local ChangeHistoryService = game:GetService("ChangeHistoryService")
local Selection = game:GetService("Selection")

local BASE = "http://127.0.0.1:38741"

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

local MAX_BOX = 15000 -- keep TextBox contents safely under Roblox's text limit

----------------------------------------------------------------------
-- Core logic
----------------------------------------------------------------------

local function extractId(s)
	if type(s) ~= "string" then return nil end
	return s:match("rbxassetid://(%d+)") or s:match("[?&]id=(%d+)") or s:match("^(%d+)$")
end

local function isHauler(inst)
	return inst.Parent == ServerStorage and (inst.Name == "HaulerExport" or inst.Name == "HaulerMapping")
end

local function scan()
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
		if inst:IsA("LuaSourceContainer") and not isHauler(inst) then
			local ok, src = pcall(function() return inst.Source end)
			if ok and type(src) == "string" then
				for id in src:gmatch("rbxassetid://(%d+)") do add(id, "Unknown") end
			end
		end
	end
	return order, found
end

local function applyMapping(mapping)
	local recording = ChangeHistoryService:TryBeginRecording("Hauler apply mapping")
	local changed = 0
	for _, inst in ipairs(game:GetDescendants()) do
		for _, t in ipairs(TARGETS) do
			if inst:IsA(t[1]) then
				local ok, value = pcall(function() return inst[t[2]] end)
				local id = ok and extractId(value)
				if id and mapping[id] then
					if pcall(function() inst[t[2]] = "rbxassetid://" .. tostring(mapping[id]) end) then
						changed += 1
					end
				end
			end
		end
		if inst:IsA("LuaSourceContainer") and not isHauler(inst) then
			local ok, src = pcall(function() return inst.Source end)
			if ok and type(src) == "string" then
				local count = 0
				local newSrc = src:gsub("rbxassetid://(%d+)", function(id)
					if mapping[id] then
						count += 1
						return "rbxassetid://" .. tostring(mapping[id])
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
	return changed
end

local function getOrCreateScript(name, defaultSource)
	local s = ServerStorage:FindFirstChild(name)
	if not s then
		s = Instance.new("Script")
		s.Name = name
		s.Enabled = false
		s.Source = defaultSource or ""
		s.Parent = ServerStorage
	end
	return s
end

----------------------------------------------------------------------
-- Talking to the Hauler app
----------------------------------------------------------------------

local token = plugin:GetSetting("HaulerToken") or ""

local function request(method, path, body)
	local ok, res = pcall(function()
		return HttpService:RequestAsync({
			Url = BASE .. path,
			Method = method,
			Headers = { ["Content-Type"] = "application/json", ["X-Hauler-Token"] = token },
			Body = body and HttpService:JSONEncode(body) or nil,
		})
	end)
	if not ok then
		return nil, tostring(res)
	end
	if not res.Success then
		if res.StatusCode == 401 then return nil, "wrong token" end
		return nil, res.StatusCode .. " " .. tostring(res.StatusMessage)
	end
	return HttpService:JSONDecode(res.Body)
end

----------------------------------------------------------------------
-- UI
----------------------------------------------------------------------

local theme = settings().Studio.Theme
local function color(guide, mod)
	return theme:GetColor(guide, mod or Enum.StudioStyleGuideModifier.Default)
end

local widget = plugin:CreateDockWidgetPluginGui(
	"HaulerWidget",
	DockWidgetPluginGuiInfo.new(Enum.InitialDockState.Right, false, false, 380, 700, 300, 400)
)
widget.Title = "Hauler"

local root = Instance.new("ScrollingFrame")
root.Size = UDim2.fromScale(1, 1)
root.BackgroundColor3 = color(Enum.StudioStyleGuideColor.MainBackground)
root.BorderSizePixel = 0
root.AutomaticCanvasSize = Enum.AutomaticSize.Y
root.CanvasSize = UDim2.new()
root.ScrollBarThickness = 6
root.Parent = widget

local layout = Instance.new("UIListLayout")
layout.Padding = UDim.new(0, 8)
layout.SortOrder = Enum.SortOrder.LayoutOrder
layout.Parent = root

local padding = Instance.new("UIPadding")
padding.PaddingTop = UDim.new(0, 10)
padding.PaddingBottom = UDim.new(0, 10)
padding.PaddingLeft = UDim.new(0, 10)
padding.PaddingRight = UDim.new(0, 14)
padding.Parent = root

local order = 0
local function nextOrder()
	order += 1
	return order
end

local function makeLabel(text, bold)
	local l = Instance.new("TextLabel")
	l.BackgroundTransparency = 1
	l.Size = UDim2.new(1, 0, 0, 0)
	l.AutomaticSize = Enum.AutomaticSize.Y
	l.TextWrapped = true
	l.TextXAlignment = Enum.TextXAlignment.Left
	l.Font = bold and Enum.Font.SourceSansBold or Enum.Font.SourceSans
	l.TextSize = bold and 18 or 14
	l.TextColor3 = color(Enum.StudioStyleGuideColor.MainText)
	l.Text = text
	l.LayoutOrder = nextOrder()
	l.Parent = root
	return l
end

local function makeButton(text, onClick)
	local b = Instance.new("TextButton")
	b.Size = UDim2.new(1, 0, 0, 32)
	b.Font = Enum.Font.SourceSansSemibold
	b.TextSize = 16
	b.Text = text
	b.TextColor3 = color(Enum.StudioStyleGuideColor.ButtonText)
	b.BackgroundColor3 = color(Enum.StudioStyleGuideColor.Button)
	b.BorderColor3 = color(Enum.StudioStyleGuideColor.ButtonBorder)
	b.AutoButtonColor = true
	b.LayoutOrder = nextOrder()
	b.Activated:Connect(onClick)
	b.Parent = root
	return b
end

local function makeBox(height, placeholder, multiline)
	local t = Instance.new("TextBox")
	t.Size = UDim2.new(1, 0, 0, height)
	t.MultiLine = multiline
	t.TextWrapped = true
	t.ClearTextOnFocus = false
	t.TextXAlignment = Enum.TextXAlignment.Left
	t.TextYAlignment = multiline and Enum.TextYAlignment.Top or Enum.TextYAlignment.Center
	t.Font = Enum.Font.Code
	t.TextSize = 13
	t.PlaceholderText = placeholder
	t.Text = ""
	t.TextColor3 = color(Enum.StudioStyleGuideColor.MainText)
	t.PlaceholderColor3 = color(Enum.StudioStyleGuideColor.DimmedText)
	t.BackgroundColor3 = color(Enum.StudioStyleGuideColor.InputFieldBackground)
	t.BorderColor3 = color(Enum.StudioStyleGuideColor.InputFieldBorder)
	t.LayoutOrder = nextOrder()
	t.Parent = root
	return t
end

local function setStatus(label, msg, isError)
	label.Text = msg
	label.TextColor3 = isError and Color3.fromRGB(220, 80, 80) or color(Enum.StudioStyleGuideColor.MainText)
end

makeLabel("Hauler", true)
makeLabel("Only move assets you own or have permission to move.")

-- Connection
makeLabel("Connection", true)
makeLabel("Open the Hauler app, copy the token from its setup page, and paste it here.")
local tokenBox = makeBox(28, "paste token", false)
tokenBox.Text = token
local connStatus = makeLabel("")
tokenBox.FocusLost:Connect(function()
	token = tokenBox.Text:gsub("%s", "")
	plugin:SetSetting("HaulerToken", token)
end)
makeButton("Test connection", function()
	token = tokenBox.Text:gsub("%s", "")
	plugin:SetSetting("HaulerToken", token)
	local res, err = request("GET", "/ping")
	if res then
		setStatus(connStatus, "Connected to Hauler v" .. tostring(res.version) .. ".")
	else
		setStatus(connStatus, "Can't reach Hauler: " .. err .. ". Is the app open? Did you allow HTTP requests?", true)
	end
end)

-- Send and apply
makeLabel("Send & apply", true)
makeLabel("Scans this place, sends the assets to Hauler, and swaps in the new IDs when it's done.")
local jobStatus = makeLabel("")

-- which sections to send
local include = { Image = true, Audio = true, Mesh = true, Animation = false, Unknown = true }
local function makeToggle(label, kind)
	local b
	local function refresh()
		b.Text = (include[kind] and "[x]  " or "[  ]  ") .. label
	end
	b = makeButton("", function()
		include[kind] = not include[kind]
		refresh()
	end)
	refresh()
end
makeToggle("Images", "Image")
makeToggle("Audio", "Audio")
makeToggle("Meshes & models", "Mesh")
makeToggle("Animations (can't be moved yet)", "Animation")

local function applyFromHauler()
	local res, err = request("GET", "/mapping")
	if not res then
		setStatus(jobStatus, "Couldn't get results: " .. tostring(err), true)
		return
	end
	local changed = applyMapping(res.mapping or {})
	setStatus(jobStatus, ("Replaced %d references. Ctrl+Z undoes it."):format(changed))
end

local polling = false
local function startPolling()
	if polling then return end
	polling = true
	task.spawn(function()
		local sawRunning = false
		while widget.Enabled do
			local s, err = request("GET", "/status")
			if not s then
				setStatus(jobStatus, "Lost connection to Hauler: " .. tostring(err), true)
				break
			end
			if s.status == "running" then sawRunning = true end
			if s.status == "queued" then
				setStatus(jobStatus, "Waiting: press Start in the Hauler app.")
			else
				setStatus(jobStatus, ("Hauler: %s (%d/%d, %d failed)"):format(s.status, s.done, s.total, s.failed))
			end
			if s.status == "done" and sawRunning then
				applyFromHauler()
				break
			end
			if s.status == "stopped" or s.status == "error" or s.status == "idle" then break end
			task.wait(2)
		end
		polling = false
	end)
end

makeButton("Scan place & send to Hauler", function()
	token = tokenBox.Text:gsub("%s", "")
	plugin:SetSetting("HaulerToken", token)
	local ids, kinds = scan()
	if #ids == 0 then
		setStatus(jobStatus, "No asset IDs found in this place.")
		return
	end
	local list = {}
	for _, id in ipairs(ids) do
		if include[kinds[id]] ~= false then
			table.insert(list, { id = id, kind = kinds[id] })
		end
	end
	if #list == 0 then
		setStatus(jobStatus, "Nothing to send: no assets in the sections you ticked.")
		return
	end
	local res, err = request("POST", "/scan", { assets = list })
	if not res then
		setStatus(jobStatus, "Couldn't reach Hauler: " .. tostring(err), true)
		return
	end
	setStatus(jobStatus, ("Sent %d assets to Hauler."):format(#list))
	startPolling()
end)
makeButton("Apply results from Hauler", applyFromHauler)

-- Manual mode
makeLabel("Manual mode (no app)", true)
makeLabel("Copy the IDs into the Hauler app's batch page, then paste mapping.json back here.")
local exportStatus = makeLabel("")
local exportBox = makeBox(90, "Asset IDs show up here. Click, Ctrl+A, Ctrl+C.", true)
makeButton("Scan place (manual)", function()
	local ids, kinds = scan()
	local counts = {}
	for _, id in ipairs(ids) do
		counts[kinds[id]] = (counts[kinds[id]] or 0) + 1
	end
	local parts = {}
	for kind, n in pairs(counts) do
		table.insert(parts, n .. " " .. kind)
	end
	table.sort(parts)
	local text = table.concat(ids, ",")
	local summary = ("Found %d unique assets (%s)."):format(#ids, #parts > 0 and table.concat(parts, ", ") or "none")
	if #text <= MAX_BOX then
		exportBox.Text = text
		setStatus(exportStatus, summary .. " Animations and meshes usually can't be moved.")
	else
		local s = getOrCreateScript("HaulerExport")
		s.Source = text
		Selection:Set({ s })
		exportBox.Text = ""
		setStatus(exportStatus, summary .. " Too many for this box: copy the Source of ServerStorage.HaulerExport instead.")
	end
end)

local applyStatus = makeLabel("")
local mappingBox = makeBox(90, '{"oldId": "newId", ...}', true)
makeButton("Apply pasted mapping", function()
	local text = mappingBox.Text
	if text == "" then
		local s = ServerStorage:FindFirstChild("HaulerMapping")
		if not s then
			s = getOrCreateScript("HaulerMapping", "{}")
			Selection:Set({ s })
			setStatus(applyStatus, "Created ServerStorage.HaulerMapping. Paste mapping.json into its Source, then press Apply again.", true)
			return
		end
		text = s.Source
	end
	local ok, mapping = pcall(function() return HttpService:JSONDecode(text) end)
	if not ok or type(mapping) ~= "table" then
		setStatus(applyStatus, "That isn't valid JSON. Paste mapping.json exactly as Hauler wrote it.", true)
		return
	end
	setStatus(applyStatus, ("Replaced %d references."):format(applyMapping(mapping)))
end)

local toolbar = plugin:CreateToolbar("Hauler")
local toggle = toolbar:CreateButton("Hauler", "Open the Hauler panel", "")
toggle.ClickableWhenViewportHidden = true
toggle.Click:Connect(function()
	widget.Enabled = not widget.Enabled
end)
widget:GetPropertyChangedSignal("Enabled"):Connect(function()
	toggle:SetActive(widget.Enabled)
end)
